# Shows rounds of work on the Discord profile: python focus-timer.py FAVOURITE [WORK] [BREAK]
import json
import subprocess
import sys
import time


def phase(dps: "subprocess.Popen[str]", favourite: str, details: str, state: str, end: int) -> None:
    timer = {"mode": "custom", "start": int(time.time()), "end": end}
    presence = {"details": details, "state": state, "timestamps": timer}
    request = json.dumps({"cmd": "show", "favourite": favourite, "presence": presence})
    print(request, file=dps.stdin, flush=True)
    line = dps.stdout.readline() if dps.stdout else ""
    answer = json.loads(line or '{"error": "dps has ended"}')

    if "error" in answer:
        sys.exit(answer["error"])

    print(f"{details}, {state}, until {time.strftime('%H:%M', time.localtime(end))}")

    if "warning" in answer:
        print(answer["warning"])


def main() -> None:
    try:
        favourite, *rest = sys.argv[1:]
        work, rest_time = (float(text) for text in (rest + ["25", "5"][len(rest) :]))
    except ValueError:
        sys.exit("Usage: python focus-timer.py FAVOURITE [WORK] [BREAK], with the times in minutes")

    dps = subprocess.Popen(
        ["dps", "presence", "pipe"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )

    try:
        for i in range(1, 1000):
            for name, minutes in (("Focus", work), ("Break", rest_time)):
                end = time.time() + minutes * 60
                phase(dps, favourite, name, f"Round {i}", int(end))
                time.sleep(max(end - time.time(), 0))
    except KeyboardInterrupt:
        pass
    finally:
        # The presence ends with the pipe
        dps.communicate()


if __name__ == "__main__":
    main()
