"""Run the production readiness checks against an explicitly selected runtime profile."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    env = os.environ.get("MASARA_ENV")
    if not env:
        print("Set MASARA_ENV explicitly. Nothing was checked.")
        return 2
    try:
        from backend.config import Session
        from backend.readiness import blockers, host_blockers, state
        from sqlalchemy.exc import SQLAlchemyError
    except (OSError, ValueError, RuntimeError) as error:
        print(f"BLOCKER: cannot load the {env} profile ({type(error).__name__})")
        return 1
    problems = [] if env == "production" else ["Select the production profile for production clearance"]
    try:
        with Session() as db:
            problems.extend(blockers(state(db)))
        problems.extend(host_blockers())
    except (OSError, SQLAlchemyError) as error:
        problems.append(f"Readiness checks could not complete ({type(error).__name__})")
    print(f"Environment: {env}")
    for problem in problems:
        print("BLOCKER:", problem)
    print("ready" if not problems else f"{len(problems)} blocker(s)")
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
