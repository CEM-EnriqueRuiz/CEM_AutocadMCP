"""A bulk delete while the user works on the same drawing, at whatever COM call and whether AutoCAD refuses one or none
(CEMENGAL/CEM_Workspace#72). The truth is the drawing's own list when the delete began, counted here."""
import random

import fake_acad
import pytest

from autocad_mcp import server as server_module
from autocad_mcp.profile import AUTOCAD
from interrupted import FOREVER, Interrupted

ON_WALLS = dict(layer="WALLS", Color=1)
FILTERS = {
    "type": lambda a, n: a.delete_entities_by_type("AcDbLine"),
    "layer": lambda a, n: a.delete_entities_by_layer("WALLS"),
    "color": lambda a, n: a.delete_entities_by_color("red"),
    "type and color": lambda a, n: a.delete_entities_by_type_and_color("AcDbLine", "red"),
}
WAYS = {**FILTERS, "all": lambda a, n: a.delete_all_entities(confirm=True), "last": lambda a, n: a.delete_last_entities(n)}


class Drawing:
    """One drawing, what the user does to it, what the delete did to it, and what was there when the delete began."""

    def __init__(self, monkeypatch, acad, app, cost=0.0):
        self.acad, self.space, self.autocad = acad, app.ActiveDocument.ModelSpace, Interrupted(monkeypatch, app, cost)
        self.by_the_tool, self.there, self.locked, self.seen = [], [], set(), None
        real, start, item = fake_acad.FakeEntity.Delete, acad._model_space, self.space.Item

        def delete(entity):
            if entity not in self.space.items:
                raise Exception("Object was erased")
            if entity.Handle in self.locked:
                raise Exception("On locked layer")
            real(entity)
            self.by_the_tool.append(entity.Handle)
            for other in entity.__dict__.get("takes", ()):
                if other in self.space.items:
                    self.space.items.remove(other)

        def read(i):
            if self.seen is None:
                self.seen = list(self.space.items)
            return item(i)

        def began(*asked):
            """It begins when AutoCAD first gives it a place, the last one, however often it refuses the calls after that."""
            self.seen = None
            drawing, walk = start(*asked)
            self.there = (self.seen or [])[:walk.end]  # none read: the drawing was empty
            return drawing, walk

        monkeypatch.setattr(self.space, "Item", read)
        monkeypatch.setattr(fake_acad.FakeEntity, "Delete", delete)
        monkeypatch.setattr(acad, "_model_space", began)

    def add(self, wall=True, **props):
        return self.space.add("AcDbLine", **ON_WALLS, **props) if wall else self.space.add("AcDbCircle", "0", Color=5, **props)

    def left(self):
        return [entity.Handle for entity in self.space.items]

    # what the user does
    def erases(self, *entities):
        for entity in entities:
            self.space.items.remove(entity)

    def draws(self):
        return self.add()  # what every filter looks for

    def blocks(self, *entities):
        """BLOCK, «convert to block»: they go, and one comes."""
        self.erases(*entities)
        return self.draws()

    def asked(self, way, count):
        """The ones of those there when it began that it was asked for."""
        if way == "last":
            return [entity.Handle for entity in self.there[len(self.there) - min(count, len(self.there)):]]
        return [entity.Handle for entity in self.there if way == "all" or entity.Layer == "WALLS"]

    def check(self, way, count, result, where=""):
        """Points 1 to 3: it deletes none that was not there, none of the last but the ones asked for, and each one asked for
        that is still there is counted, as failed or as not looked at."""
        wanted, where = self.asked(way, count), (where, result["message"])
        assert result["deleted_handles"] == self.by_the_tool and result["deleted_count"] == len(self.by_the_tool), where
        assert set(self.by_the_tool) <= set(wanted), (*where, "it deleted what nobody asked for", set(self.by_the_tool) - set(wanted))
        still = set(wanted) & set(self.left())
        unseen, failed = result.get("not_checked", 0) + result.get("remaining", 0), result.get("failed_count", 0)
        assert ("truncated" in result) == (unseen > 0), where
        assert len(still - self.locked) <= unseen and len(still) <= unseen + failed, (*where, "left behind without a word", still - self.locked)
        if way == "last":
            assert result["deleted_count"] + failed + unseen <= len(wanted), (*where, "it counts more than it was asked for")


@pytest.fixture
def drawing(monkeypatch, acad, app):
    return Drawing(monkeypatch, acad, app)


# One thing the user does, at each of the calls

ACTS = {
    "a block of two old ones": lambda d, old, rest: d.blocks(*old[1:3]),
    "a block of two it still has to look at": lambda d, old, rest: d.blocks(*rest[-3:-1]),
    "erases one and draws one": lambda d, old, rest: (d.erases(old[1]), d.draws()),
    "erases one and draws one nobody looks for": lambda d, old, rest: (d.erases(old[1]), d.add(wall=False)),
    "erases the last one and draws one": lambda d, old, rest: (d.erases(rest[-1]), d.draws()),
    "erases one": lambda d, old, rest: d.erases(old[1]),
    "erases the last one": lambda d, old, rest: d.erases(rest[-1]),
    "draws one": lambda d, old, rest: d.draws(),
    "draws eight and erases one": lambda d, old, rest: ([d.draws() for _ in range(8)], d.erases(old[1])),
    "a block of the six last ones": lambda d, old, rest: d.blocks(*rest[-6:]),
}


def at_each_call(drawing, way, act, seconds, then=None):
    """The same delete again and again, the user acting one call later each time; gives each answer."""
    call = 0
    while True:
        call += 1
        drawing.space.items.clear()
        drawing.by_the_tool.clear()
        old = [drawing.add(wall=False) for _ in range(8)]
        rest = [drawing.add(wall=way in ("last", "all") or n % 3 > 0) for n in range(20)]
        drawing.autocad._at_call.clear()
        drawing.autocad.ends()
        began, done = drawing.autocad.calls, []

        def person():
            if drawing.autocad.calls == began + call:
                living, others = ([entity for entity in some if entity in drawing.space.items] for some in (rest, old))
                if len(living) >= 6 and len(others) >= 3:
                    act(drawing, others, living)
                    done.append(True)
                drawing.autocad.busy_until = drawing.autocad.now + seconds

        drawing.autocad.person = person
        result = WAYS[way](drawing.acad, 20)
        drawing.autocad.person = None
        drawing.autocad.ends()
        if "error" not in result:
            yield call, result
        if drawing.autocad.calls - began < call:
            return
        drawing.acad._cut.clear()


@pytest.mark.parametrize("seconds", [0, 1], ids=["AutoCAD refuses nothing", "AutoCAD refuses calls for a second"])
@pytest.mark.parametrize("act", ACTS)
@pytest.mark.parametrize("way", WAYS)
def test_whatever_the_user_does_at_whatever_call(drawing, way, act, seconds):
    seen = 0
    for call, result in at_each_call(drawing, way, ACTS[act], seconds):
        drawing.check(way, 20, result, f"call {call}")
        if "block of the six" not in act and act != "erases the last one and draws one":
            assert "truncated" not in result, (call, result["message"])  # it knows where they are: it goes on
        seen += 1
    assert seen > 60


@pytest.mark.parametrize("way", WAYS)
def test_what_is_drawn_while_autocad_refuses_the_first_calls_was_not_there(drawing, way):
    """It has read the last one; AutoCAD refuses the next call for a second, and the user draws one: it does not begin again."""
    for call in range(1, 25):
        drawing.space.items.clear()
        drawing.by_the_tool.clear()
        drawing.acad._cut.clear()
        made, theirs = [drawing.add() for _ in range(12)], []
        began = drawing.autocad.calls

        def person():
            if drawing.seen is not None and drawing.autocad.calls >= began + call and not theirs:
                theirs.append(drawing.draws())
                drawing.autocad.busy_until = drawing.autocad.now + 1

        drawing.autocad.person, drawing.seen = person, None
        result = WAYS[way](drawing.acad, 12)
        drawing.autocad.person = None
        assert theirs and drawing.left() == [theirs[0].Handle] and result["deleted_count"] == len(made), (call, result["message"])


def test_qa_a_block_of_two_old_ones_is_not_one_of_the_last_thirty(drawing):
    """R-1 of QA: after ten deletes the user blocks two old entities."""
    made = [drawing.add() for _ in range(100)]
    blocks = []

    def person():
        if drawing.autocad.deletes == 10 and not blocks:
            blocks.append(drawing.blocks(*made[5:7]))

    drawing.autocad.person = person
    result = drawing.acad.delete_last_entities(30)
    assert blocks[0] in drawing.space.items and result["deleted_handles"] == [entity.Handle for entity in made[-30:]]


@pytest.mark.parametrize("way", WAYS)
def test_the_drawing_changes_twice_in_a_row(drawing, way):
    """Once found again, the entity it had read is not the next one any more: it must be read again, and looked after again. The
    user changes it at two calls, every pair of them close enough to fall on two checks in a row."""
    def run(first, second):
        drawing.space.items.clear()
        drawing.by_the_tool.clear()
        drawing.acad._cut.clear()
        old = [drawing.add(wall=False) for _ in range(5)]
        rest = [drawing.add(wall=way in ("last", "all") or n % 2 == 0) for n in range(8)]
        began = drawing.autocad.calls

        def person():
            call = drawing.autocad.calls - began
            if call == first:
                drawing.blocks(*[entity for entity in old[:2] if entity in drawing.space.items])
            elif call == second:
                drawing.erases(*[entity for entity in (old[3], rest[-2]) if entity in drawing.space.items])
                drawing.draws()

        drawing.autocad.person = person
        result = WAYS[way](drawing.acad, 8)
        drawing.autocad.person = None
        if "error" not in result:
            drawing.check(way, 8, result, f"calls {first} and {second}")
        return drawing.autocad.calls - began

    calls = run(0, 0)  # the user does nothing
    assert calls > 40
    for first in range(1, calls + 1):
        for second in range(first + 1, first + 26):
            run(first, second)


# Anything, at random

@pytest.mark.parametrize("way", WAYS)
def test_a_user_at_work_at_random(monkeypatch, acad, app, way):
    """A fixed seed: erases, draws, makes a block or nothing, at any call, and AutoCAD refuses for a while or not at all."""
    drawing, did, stops = Drawing(monkeypatch, acad, app), 0, 0
    for seed in range(400):
        rng = random.Random(f"{way} {seed}")
        drawing.space.items.clear()
        drawing.by_the_tool.clear()
        acad._cut.clear()
        acad._unfinished.clear()
        made = [drawing.add(wall=rng.random() < 0.6) for _ in range(rng.randint(1, 60))]
        drawing.locked = {entity.Handle for entity in made if rng.random() < 0.1}
        for entity in made:
            if rng.random() < 0.1:
                entity.takes = rng.sample(made, min(len(made), rng.randint(1, 3)))
        count, rate = rng.randint(1, len(made) + 2), rng.choice((0.01, 0.05, 0.3))

        def person():
            nonlocal did
            if drawing.autocad.now < drawing.autocad.busy_until or rng.random() >= rate:
                return
            here, act = drawing.space.items, rng.choice(("erase", "draw", "block", "nothing"))
            if act == "draw":
                drawing.draws()
            elif act != "nothing" and here:
                some = rng.sample(here, min(len(here), rng.randint(1, 4)))
                drawing.blocks(*some) if act == "block" else drawing.erases(*some)
            did += act != "nothing"
            drawing.autocad.busy_until = drawing.autocad.now + rng.choice((0, 0, 0.5, 3, FOREVER if rng.random() < 0.1 else 0))

        drawing.autocad.person = person
        result = WAYS[way](acad, count)
        drawing.autocad.person = None
        drawing.autocad.ends()
        if "error" in result:  # it could not begin
            # «index»: as it began, the last one went and another came between two calls, so the count says nothing
            assert drawing.by_the_tool == [] and any(why in result["error"] for why in ("busy", "changed meanwhile", "index out of range")), (seed, result)
            continue
        drawing.check(way, count, result, f"seed {seed}")
        stops += "changed meanwhile" in result["message"]
    assert did > 400 and stops > 5, (did, stops)  # or it proved nothing


def test_by_handles_a_user_at_work_at_random(monkeypatch, acad, app):
    drawing = Drawing(monkeypatch, acad, app)
    for seed in range(200):
        rng = random.Random(f"handles {seed}")
        drawing.space.items.clear()
        drawing.by_the_tool.clear()
        made = [drawing.add() for _ in range(30)]
        asked = [entity.Handle for entity in rng.sample(made, 15)]

        def person():
            if rng.random() < 0.05 and drawing.space.items:
                some = rng.sample(drawing.space.items, 1)
                rng.choice((drawing.blocks, drawing.erases))(*some)
                drawing.autocad.busy_until = drawing.autocad.now + rng.choice((0, 0.5))

        drawing.autocad.person = person
        result = acad.delete_entities_by_handles(asked)
        drawing.autocad.person = None
        drawing.autocad.ends()
        if "error" in result:
            assert not drawing.by_the_tool
            continue
        assert result["deleted_handles"] == drawing.by_the_tool and set(drawing.by_the_tool) <= set(asked), seed
        assert result["deleted_count"] + result.get("failed_count", 0) + len(result["not_found"]) + result.get("not_checked", 0) == 15, seed
        assert not set(asked) & set(drawing.left()) - set(result.get("not_checked_handles", [])), seed


# Nobody at work

@pytest.mark.parametrize("way", WAYS)
def test_with_nobody_at_work_it_deletes_the_same_and_answers_the_same(monkeypatch, acad, app, way):
    """What it should do is worked out here, on the list of the beginning; some take up to four others with them, some cannot go."""
    drawing, stops = Drawing(monkeypatch, acad, app), 0
    for seed in range(400):
        rng = random.Random(f"nobody {way} {seed}")
        drawing.space.items.clear()
        drawing.by_the_tool.clear()
        acad._cut.clear()
        made = [drawing.add(wall=rng.random() < 0.6) for _ in range(rng.randint(1, 60))]
        drawing.locked = {entity.Handle for entity in made if rng.random() < 0.1}
        for entity in made:
            if rng.random() < 0.15:
                near = made.index(entity) + rng.randint(-5, 5)
                entity.takes = rng.choice((rng.sample(made, min(len(made), rng.randint(1, 4))), made[max(0, near):][:rng.randint(1, 4)]))
        count = rng.randint(1, len(made))
        wanted = made[-count:] if way == "last" else [entity for entity in made if way == "all" or entity.Layer == "WALLS"]
        gone, deleted, failed = set(), [], 0
        for entity in wanted:
            if entity.Handle in gone:
                continue
            if entity.Handle in drawing.locked:
                failed += 1
                continue
            deleted.append(entity.Handle)
            gone |= {entity.Handle, *(other.Handle for other in entity.__dict__.get("takes", ()))}
        result = WAYS[way](acad, count)
        done = result["deleted_handles"]
        if "truncated" in result:  # only when the last ones of all went with another; and calling again finishes
            stops += 1
            assert "changed meanwhile" in result["message"] and made[-1].Handle not in drawing.left(), (seed, result["message"])
            if way == "last":
                assert done == deleted[:len(done)], seed
                continue
            failed -= result.get("failed_count", 0)
            result = WAYS[way](acad, count)
            done = done + result["deleted_handles"]
        assert done == deleted and "truncated" not in result, (seed, result["message"])
        assert result.get("failed_count", 0) >= failed and drawing.left() == [entity.Handle for entity in made if entity.Handle not in gone], seed
    assert stops < 20, stops


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("taken", range(15, 40))
def test_whichever_goes_with_another_none_is_left_behind(drawing, way, taken):
    """Also the one right before the ones asked for, and the last one of all."""
    made = [drawing.add() for _ in range(40)]
    made[20].takes = [made[taken]] if taken != 20 else []
    result = WAYS[way](drawing.acad, 20)
    assert drawing.left() == ([entity.Handle for entity in made[:20] if entity is not made[taken]] if way == "last" else [])
    assert "truncated" not in result and "failed_count" not in result


# When it stops

def lost(drawing, count=20):
    """The user blocks the six last ones after four deletes: it cannot tell any more which are the ones there were."""
    made, done = [drawing.add() for _ in range(40)], []

    def person():
        if drawing.autocad.deletes == 4 and not done:
            done.append(drawing.blocks(*made[-6:]))

    drawing.autocad.person = person
    result = drawing.acad.delete_last_entities(count)
    drawing.autocad.person = None
    return result


def test_the_last_ones_stopped_by_a_change_are_not_to_be_asked_for_by_that_count(drawing):
    result = lost(drawing)
    assert result["truncated"] is True and result["deleted_count"] == 4 and result["remaining"] == 16
    assert result["message"] == ("Deleted 4 entities (last 20) and stopped because the drawing changed meanwhile: 16 of them were not checked, and "
                                 "they may not be the last ones any more. Look at the drawing and ask again for how many to delete")
    before = drawing.left()
    again = drawing.acad.delete_last_entities(16)
    assert "has changed" in again["error"] and "Nothing was deleted" in again["error"] and drawing.left() == before
    assert drawing.acad.delete_last_entities(16)["deleted_handles"] == before[-16:]  # asked again, knowing it


def test_a_filter_stopped_by_a_change_goes_on_when_called_again(drawing):
    made, done = [drawing.add() for _ in range(40)], []

    def person():
        if drawing.autocad.deletes == 4 and not done:
            done.append(drawing.blocks(*made[-6:]))

    drawing.autocad.person = person
    result = drawing.acad.delete_entities_by_layer("WALLS")
    assert "stopped because the drawing changed meanwhile: 36 entities were not checked. Call it again" in result["message"]
    assert done[0] in drawing.space.items
    assert "truncated" not in drawing.acad.delete_entities_by_layer("WALLS") and drawing.left() == []


@pytest.mark.parametrize("way", WAYS)
def test_when_the_user_brings_back_what_it_deleted_it_stops_and_says_so(drawing, way):
    """UNDO puts them back in their places."""
    made, undone = [drawing.add() for _ in range(30)], []

    def person():
        if drawing.autocad.deletes == 3 and not undone:
            undone.append(True)
            drawing.space.items[:] = made

    drawing.autocad.person = person
    result = WAYS[way](drawing.acad, 20)
    assert result["truncated"] is True and "the drawing changed meanwhile" in result["message"]
    assert result["deleted_count"] == 3 and drawing.left() == [entity.Handle for entity in made]


@pytest.mark.parametrize("way", WAYS)
def test_a_user_who_never_stops_does_not_take_it_past_its_time(monkeypatch, acad, app, way):
    """The drawing changes between every two checks, so it is for ever finding its place again: it ends on time, with its counts."""
    drawing = Drawing(monkeypatch, acad, app, cost=0.035)  # what a COM call took in a real drawing
    old, rest = [drawing.add(wall=False) for _ in range(3000)], [drawing.add() for _ in range(60)]
    began = drawing.autocad.now

    def person():
        if drawing.there and drawing.autocad.calls % 4 == 0 and len(old) > 10:
            drawing.erases(old.pop(0))

    drawing.autocad.person = person
    result = WAYS[way](acad, 60)
    took = drawing.autocad.now - began
    drawing.check(way, 60, result)
    assert "stopped after 40 s" in result["message"]
    assert server_module.TOOL_BUDGET <= took < server_module.TOOL_BUDGET + 2 < AUTOCAD.call_timeout, took


@pytest.mark.parametrize("way", WAYS)
def test_out_of_time_when_the_only_one_left_goes_it_does_not_stop_for_none(drawing, way):
    made, gone = [drawing.add() for _ in range(3)], []

    def person():
        if drawing.autocad.deletes == 1:
            drawing.autocad.now = 1000.0
        elif drawing.autocad.deletes == 2 and not gone:
            gone.append(drawing.erases(made[2]))

    drawing.autocad.person = person
    result = WAYS[way](drawing.acad, 3)
    assert gone and result["deleted_count"] == 2 and "truncated" not in result, result["message"]


@pytest.mark.parametrize("way", FILTERS)
def test_out_of_time_it_counts_the_one_it_jumped_over(drawing, way):
    """The user erases one it had passed by: the next one, that it has to delete, takes its place."""
    others, wall, more = [drawing.add(wall=False) for _ in range(20)], drawing.add(), [drawing.add(wall=False) for _ in range(20)]
    began = None

    def person():
        nonlocal began
        if drawing.there and began is None:
            began = drawing.autocad.calls
        if began and drawing.autocad.calls == began + 2 * 20 and others[0] in drawing.space.items:
            drawing.erases(others[0])
        if began and others[0] not in drawing.space.items and drawing.autocad.calls >= began + 2 * 24:
            drawing.autocad.now = 1000.0

    drawing.autocad.person = person
    result = WAYS[way](drawing.acad, 0)
    assert "stopped after 40 s" in result["message"] and wall in drawing.space.items
    looked_at = len(drawing.space.items) - result["not_checked"]
    assert drawing.space.items.index(wall) >= looked_at, (looked_at, drawing.space.items.index(wall))


@pytest.mark.parametrize("way", ["all", "last"])
def test_one_that_could_not_go_and_then_could_is_only_deleted(drawing, way):
    """The user unlocks its layer and erases an old one, so it is looked at again: it is not counted as failed too."""
    old, made = [drawing.add() for _ in range(2)], [drawing.add() for _ in range(10)]
    drawing.locked, done = {made[3].Handle}, []

    def person():
        if drawing.autocad.deletes == len(old) * (way == "all") + 4 and not done:
            done.append(drawing.locked.clear())
            drawing.erases(made[5])

    drawing.autocad.person = person
    result = WAYS[way](drawing.acad, 10)
    assert done and "truncated" not in result
    if made[3].Handle in result["deleted_handles"]:
        assert "failed_count" not in result, result
    else:
        assert result["failed_count"] == 1 and made[3].Handle in drawing.left()


def test_refused_at_its_very_last_call_it_does_not_say_that_none_is_left(drawing):
    """Half way through the ones it does not look for, the user erases one it had passed by, draws one and goes on working."""
    others = [drawing.add(wall=False) for _ in range(20)]
    wall = drawing.add()
    for call in range(1, 120):
        drawing.autocad.command(seconds=FOREVER, call=call)
        began, erased = drawing.autocad.calls, []

        def person():
            if drawing.autocad.calls == began + 45 and call > 45:
                erased.append(drawing.space.items.index(others[0]))
                drawing.erases(others[0])
                drawing.add(wall=False)

        drawing.autocad.person = person
        result = drawing.acad.delete_entities_by_layer("WALLS")
        drawing.autocad.person = None
        drawing.autocad._at_call.clear()
        drawing.autocad.ends()
        if "error" not in result and wall in drawing.space.items:
            assert result["truncated"] is True and result["not_checked"] > 0, (call, result["message"])
        others = [entity for entity in drawing.space.items if entity is not wall]
        drawing.space.items[:] = [*others[:20], wall]


def test_one_that_cannot_be_read_next_to_the_last_one_is_not_forgotten_when_that_one_goes(drawing, monkeypatch):
    made, item, gone = [drawing.add() for _ in range(40)], drawing.space.Item, []

    def read(i):
        if drawing.space.items[i] is made[-2]:
            raise Exception("Not readable")
        return item(i)

    def person():
        if drawing.autocad.deletes == 4 and not gone:
            gone.append(drawing.erases(made[-1]))

    monkeypatch.setattr(drawing.space, "Item", read)
    drawing.autocad.person = person
    result = drawing.acad.delete_last_entities(20)
    still = len(set(drawing.left()) & {entity.Handle for entity in made[-20:]})
    assert gone and 0 < still <= result.get("remaining", 0) + result.get("failed_count", 0), (still, result)


@pytest.mark.parametrize("place", [1, 2, 4, 21])
def test_one_that_cannot_be_read_near_an_end_does_not_stop_the_others(drawing, place, monkeypatch):
    """Counted from the end; 21 is the one right before the ones asked for, which is not looked at."""
    made, item = [drawing.add() for _ in range(40)], drawing.space.Item
    broken = made[-place]

    def read(i):
        if drawing.space.items[i] is broken:
            raise Exception("Not readable")
        return item(i)

    monkeypatch.setattr(drawing.space, "Item", read)
    result = drawing.acad.delete_last_entities(20)
    if place in (1, 21):  # as before: it does not begin without the last one, or the one that tells where they begin
        assert result == {"error": "Failed to delete entities (last 20): Not readable"} and len(drawing.left()) == 40
    else:
        assert result["deleted_count"] == 19 and result["failed_count"] == 1 and result["first_error"] == "Not readable"
        assert "truncated" not in result
