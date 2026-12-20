"""A fake AutoCAD as COM reaches it while its user works: every call goes through here, costs time of an invented clock, and
is refused while a command of the user runs (CEMENGAL/CEM_Workspace#72). No test waits."""
import fake_acad
import pythoncom

from autocad_mcp import server as server_module

FOREVER = 10_000


class Interrupted:
    def __init__(self, monkeypatch, app, cost=0.0):
        self.now, self.busy_until, self.cost, self.calls, self.deletes = 0.0, 0.0, cost, 0, 0
        self.app, self._at_call, self._at_delete, self._ending = app, {}, {}, None
        self.restless = None  # (from what time on, seconds): a command after every call it takes
        self.person = None  # called as each call arrives, before AutoCAD answers it: what the user does right then
        monkeypatch.setattr(server_module.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(server_module.time, "sleep", self._pass)  # the core's too: it is the same module
        monkeypatch.setattr(server_module.win32com.client, "GetActiveObject", lambda progid: Through(self, app))

    def _pass(self, seconds):
        self.now += seconds

    def command(self, seconds=FOREVER, call=None, delete=None, does=None):
        """The user starts a command at that call, or right after that delete, from now on; `does` is what it leaves."""
        if call is not None:
            self._at_call[self.calls + call] = (seconds, does)
        else:
            self._at_delete[self.deletes + delete] = (seconds, does)

    def ends(self):
        """The user finishes the command that was running, or presses Esc."""
        self.busy_until = self.now

    def _start(self, command):
        if command:
            self.busy_until, self._ending = self.now + command[0], command[1]

    def through(self):
        """One call arrives at AutoCAD."""
        self.calls += 1
        if self.person:
            self.person()
        self._start(self._at_call.pop(self.calls, None))
        if self.now < self.busy_until:  # refused at once
            raise pythoncom.com_error(fake_acad.RPC_E_CALL_REJECTED, "Call was rejected by callee.", None, None)
        self._pass(self.cost)
        does, self._ending = self._ending, None
        if does:
            does()
        if self.restless and self.now >= self.restless[0]:
            self.busy_until = self.now + self.restless[1]

    def deleted(self):
        self.deletes += 1
        self._start(self._at_delete.pop(self.deletes, None))


class Through:
    """One COM object of it."""

    def __init__(self, autocad, target):
        self.__dict__.update(_autocad=autocad, _target=target)

    def __getattr__(self, name):
        value = getattr(self._target, name) if name.startswith("_") else self._read(name)
        return value

    def _read(self, name):
        if callable(getattr(type(self._target), name, None)) or callable(self._target.__dict__.get(name)):
            return lambda *arguments: self._call(name, arguments)
        self._autocad.through()
        return self._given(getattr(self._target, name))

    def _call(self, name, arguments):
        self._autocad.through()
        result = getattr(self._target, name)(*arguments)
        if name == "Delete":
            self._autocad.deleted()
        return self._given(result)

    def _given(self, value):
        return Through(self._autocad, value) if type(value).__module__ == fake_acad.__name__ else value

    def __setattr__(self, name, value):
        self._autocad.through()
        setattr(self._target, name, value)
