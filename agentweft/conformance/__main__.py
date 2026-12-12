import json
import sys

from . import checks


def main(argv):
    """-> the exit code: 0 when every check passes, 1 when one fails, 2 when
    the command line names no adapter it can load."""
    args = list(argv)
    folder = None
    if "--fixtures" in args:
        at = args.index("--fixtures")
        if at + 1 >= len(args):
            print("--fixtures needs a folder")
            return 2
        folder = args[at + 1]
        del args[at:at + 2]
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    client = "--client" in args
    args = [a for a in args if a != "--client"]
    if len(args) != 1:
        print("usage: python -m agentweft.conformance [--client] <adapter"
              " name or module:Class> [--fixtures DIR] [--json]")
        return 2
    try:
        if client:
            from . import clients

            report = clients.run(args[0], folder)
        else:
            report = checks.run(args[0], folder)
    except (ValueError, ImportError, AttributeError) as e:
        print(str(e))
        return 2
    if as_json:
        print(json.dumps(report, indent=2))
    elif client:
        for c in report["checks"]:
            print(("  ok   " if c["result"] == checks.OK else "  FAIL ")
                  + c["id"] + "  " + c["detail"])
        print(report["client"] + ": " + ("passed" if report["passed"]
                                         else "failed") + ", "
              + str(len(report["checks"])) + " checks")
    else:
        for c in report["checks"]:
            print(("  ok   " if c["result"] == checks.OK else "  FAIL ")
                  + c["id"] + "  " + c["detail"])
        print(report["adapter"] + " (" + report["wire"] + "): "
              + ("passed" if report["passed"] else "failed") + ", level "
              + report["level"] + ", " + str(len(report["checks"]))
              + " checks")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
