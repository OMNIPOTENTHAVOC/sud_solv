"""
Sudoku CSP Solver — Flask backend with full decision trace.
POST /solve    -> solves puzzle, returns board + step-by-step trace
POST /validate -> checks for conflicts
GET  /health   -> liveness check
"""
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

def _build_peers():
    result = []
    for i in range(81):
        r, c = divmod(i, 9)
        br, bc = (r // 3) * 3, (c // 3) * 3
        p = set()
        for j in range(9):
            p.add(r * 9 + j)
            p.add(j * 9 + c)
        for dr in range(3):
            for dc in range(3):
                p.add((br + dr) * 9 + (bc + dc))
        p.discard(i)
        result.append(frozenset(p))
    return result

PEERS = _build_peers()


def init_domains(board):
    domains = []
    for i in range(81):
        if board[i]:
            domains.append({board[i]})
        else:
            d = set(range(1, 10))
            for p in PEERS[i]:
                d.discard(board[p])
            domains.append(d)
    return domains


def forward_check(board, domains, idx, val):
    """
    Remove val from all peers' domains after assigning val to cell idx.
    Returns (success, saved_domains_dict, list_of_pruned_cells).
    On failure, restores domains before returning.
    """
    saved = {}
    pruned = []
    for p in PEERS[idx]:
        if not board[p] and val in domains[p]:
            if p not in saved:
                saved[p] = set(domains[p])
            domains[p].discard(val)
            pruned.append(p)
            if not domains[p]:
                # Domain wipe-out — undo and report failure
                for k, v in saved.items():
                    domains[k] = v
                return False, {}, pruned
    return True, saved, pruned


def next_unassigned(board):
    """Pick the first unassigned cell, left-to-right top-to-bottom."""
    for i in range(81):
        if not board[i]:
            return i
    return -1


def solve_with_trace(board, domains, trace, stats, max_trace=3000):
    """
    Recursive backtracking CSP solver.
    Records every assignment, conflict, and backtrack into `trace`.

    Each trace entry:
      type     : "assign" | "conflict" | "backtrack"
      cell     : cell index (0–80)
      val      : value tried
      pruned   : list of peer cells whose domains shrank  (assign/conflict)
      restored : list of peer cells whose domains restored (backtrack)
      domain_snapshot : {cell_idx: [remaining_values]} for all unassigned cells
      reason   : human-readable explanation of the decision
    """
    idx = next_unassigned(board)
    if idx == -1:
        return True  # All cells assigned — puzzle solved

    row, col = divmod(idx, 9)

    for val in sorted(domains[idx]):
        stats["steps"] += 1
        ok, saved, pruned = forward_check(board, domains, idx, val)

        if ok:
            board[idx] = val

            if len(trace) <= max_trace:
                snapshot = {
                    str(i): sorted(domains[i])
                    for i in range(81) if not board[i]
                }
                trace.append({
                    "type": "assign",
                    "cell": idx,
                    "val": val,
                    "pruned": pruned,
                    "domain_snapshot": snapshot,
                    "reason": (
                        f"Next empty cell: R{row+1}C{col+1}. "
                        f"Assigned {val}. "
                        f"Forward-checked {len(pruned)} peer(s)."
                    )
                })
            else:
                stats["trace_truncated"] = True

            if solve_with_trace(board, domains, trace, stats, max_trace):
                return True

            board[idx] = 0
            for k, v in saved.items():
                domains[k] = v
            stats["backtracks"] += 1

            if len(trace) <= max_trace:
                snapshot = {
                    str(i): sorted(domains[i])
                    for i in range(81) if not board[i]
                }
                trace.append({
                    "type": "backtrack",
                    "cell": idx,
                    "val": val,
                    "restored": pruned,
                    "domain_snapshot": snapshot,
                    "reason": (
                        f"R{row+1}C{col+1}={val} led to contradiction deeper. "
                        f"Backtracking — restored {len(pruned)} peer domain(s)."
                    )
                })

        else:
            stats["backtracks"] += 1
            if len(trace) <= max_trace:
                snapshot = {
                    str(i): sorted(domains[i])
                    for i in range(81) if not board[i]
                }
                trace.append({
                    "type": "conflict",
                    "cell": idx,
                    "val": val,
                    "pruned": pruned,
                    "domain_snapshot": snapshot,
                    "reason": (
                        f"R{row+1}C{col+1}={val} wiped a peer domain. "
                        f"Pruning failed — skip this value immediately."
                    )
                })

    return False


def is_valid_puzzle(board):
    for i in range(81):
        if board[i]:
            for p in PEERS[i]:
                if board[p] == board[i]:
                    return False
    return True


@app.route("/solve", methods=["POST"])
def solve_route():
    data = request.get_json()
    board = list(data.get("board", []))

    if len(board) != 81:
        return jsonify({"error": "Board must have 81 cells"}), 400
    if not all(isinstance(v, int) and 0 <= v <= 9 for v in board):
        return jsonify({"error": "Each cell must be an integer 0-9"}), 400
    if not is_valid_puzzle(board):
        return jsonify({"error": "Puzzle has conflicting clues"}), 400

    domains = init_domains(board)
    initial_domains = {str(i): sorted(domains[i]) for i in range(81)}

    trace = []
    stats = {"steps": 0, "backtracks": 0, "trace_truncated": False}
    solved = solve_with_trace(board, domains, trace, stats)

    return jsonify({
        "solved": solved,
        "board": board if solved else None,
        "steps": stats["steps"],
        "backtracks": stats["backtracks"],
        "trace_truncated": stats["trace_truncated"],
        "trace": trace,
        "initial_domains": initial_domains,
        "error": None if solved else "No solution exists"
    })


@app.route("/validate", methods=["POST"])
def validate_route():
    data = request.get_json()
    board = data.get("board", [])
    if len(board) != 81:
        return jsonify({"valid": False, "error": "Need 81 cells"}), 400
    return jsonify({"valid": is_valid_puzzle(board)})


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
