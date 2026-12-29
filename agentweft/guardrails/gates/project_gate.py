import yaml

from agentweft.orchestrate import project

from .base import OBSERVED, Gate, register
from .command_gate import CommandGate

PASSED_ON = ("expect", "timeout")


@register
class ProjectGate(Gate):
    """a gate project.yml declares, run by its name through the command gate.

    the flow says which one and where it goes, on the step whose work it
    checks. the argv only comes from project.yml, the same way coverage takes
    its number from there, so a command written on the gate is refused.
    """

    name = "project"
    options = ("name",) + PASSED_ON

    def run(self, text):
        said = self.opts.get("name")
        if not said:
            return self.broke("no name. the command comes from "
                              + self.project_called())
        held = self.project or project.hold(self.where)
        if held.text is None:
            return self.broke("no project.yml at " + str(held.path)
                              + ", so there is no gate " + str(said))
        try:
            argv = held.read().gate(said)
        except ValueError as e:
            return self.broke(str(e))
        except yaml.YAMLError as e:
            return self.broke(held.called() + ": " + str(e))
        if not argv:
            return self.broke(held.called() + " has no gate " + str(said))
        inner = CommandGate(command=argv, **dict(
            (k, v) for k, v in self.opts.items() if k in PASSED_ON))
        inner.where = self.where
        r = inner.run(text)
        if r.would:
            return self.observed(str(said) + ": "
                                 + r.detail[len(OBSERVED):])
        out =(self.ok if r.ok else self.fail)(str(said) + ": " + r.detail)
        out.broke = r.broke
        out.issue = r.issue
        return out
