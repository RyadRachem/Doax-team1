"""Send the candidate reminders that are due. Run every few minutes by cron, e.g.:

*/5 * * * *  cd /app && python scripts/send_due_reminders.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.reminders import send_due_reminders  # noqa: E402


def main() -> None:
    report = send_due_reminders()
    print(
        f"reminders sent={len(report.sent)} failed={len(report.failed)} "
        f"unknown={len(report.unknown)} cancelled={len(report.cancelled)}"
    )


if __name__ == "__main__":
    main()
