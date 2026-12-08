"""
Compare the adaptive coach with the fixed-threshold coach, using posture_log.csv.

Both systems watch the same session (the fixed one only in the background).
Press B in the app when you START sitting badly on purpose, and B again when you STOP.
That gives the "truth" to compare the warnings with.

Run with:  python compare_log.py              (reads posture_log.csv)
      or:  python compare_log.py other_log.csv
"""
import csv
import sys
from datetime import datetime

SYSTEMS = {"adaptive": "alert", "fixed": "fixed_alert"}
GAP_SECONDS = 5.0  # a hole this long in the log (out of the picture) cuts a warning in two


def read_rows(path):
    """Only the lines where the app was calibrated. Each row gets a time `t` in seconds."""
    with open(path, newline="") as f:
        rows = [r for r in csv.DictReader(f) if r.get("calibrated") == "1"]
    if rows and "fixed_alert" not in rows[0]:
        raise SystemExit("This log has no fixed_alert column. Record a new session with the new app.")
    if not rows:
        return []
    start = datetime.fromisoformat(rows[0]["time"])
    for r in rows:
        r["t"] = (datetime.fromisoformat(r["time"]) - start).total_seconds()
    return rows


def episodes(rows, column):
    """Stretches of time where `column` is 1, as (start_t, end_t) pairs."""
    found, start, last_t = [], None, None
    for r in rows:
        on = r[column] == "1"
        gap = last_t is not None and r["t"] - last_t > GAP_SECONDS
        if start is not None and (not on or gap):
            found.append((start, last_t))
            start = None
        if on and start is None:
            start = r["t"]
        last_t = r["t"]
    if start is not None:
        found.append((start, last_t))
    return found


def compare(rows):
    """Returns one result dict per system."""
    marked = episodes(rows, "marked_bad")
    good_seconds = sum(1 for r in rows if r["marked_bad"] != "1")
    results = {}
    for name, column in SYSTEMS.items():
        alerts = episodes(rows, column)
        # a warning that STARTS while you did not mark bad posture = a false alert
        false_alerts = [a for a in alerts if not any(m0 <= a[0] <= m1 for m0, m1 in marked)]
        false_seconds = sum(1 for r in rows if r[column] == "1" and r["marked_bad"] != "1")
        delays, missed = [], 0
        for m0, m1 in marked:
            first = next((a0 for a0, a1 in alerts if a1 >= m0 and a0 <= m1), None)
            if first is None:
                missed += 1
            else:
                delays.append(max(0.0, first - m0))
        results[name] = {
            "alerts": len(alerts),
            "false_alerts": len(false_alerts),
            "false_alert_share": false_seconds / good_seconds if good_seconds else 0.0,
            "caught": len(delays),
            "missed": missed,
            "mean_delay": sum(delays) / len(delays) if delays else None,
        }
    return results, len(marked), len(rows)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "posture_log.csv"
    rows = read_rows(path)
    if not rows:
        print("No calibrated lines in the log yet.")
        return 1
    results, n_marked, n_rows = compare(rows)
    print(f"Log: {path}   {n_rows} seconds calibrated   {n_marked} times marked bad (B)\n")
    print(f"{'':28}{'adaptive':>12}{'fixed':>12}")
    lines = [
        ("Warnings in total", "alerts", "{:d}"),
        ("False warnings", "false_alerts", "{:d}"),
        ("Time warned while good", "false_alert_share", "{:.1%}"),
        ("Bad periods caught", "caught", "{:d}"),
        ("Bad periods missed", "missed", "{:d}"),
        ("Mean delay to warning (s)", "mean_delay", "{:.1f}"),
    ]
    for label, key, fmt in lines:
        cells = [("-" if results[s][key] is None else fmt.format(results[s][key])) for s in SYSTEMS]
        print(f"{label:28}{cells[0]:>12}{cells[1]:>12}")
    if n_marked == 0:
        print("\nTip: press B in the app when you start and stop slouching, to measure delays and misses.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
