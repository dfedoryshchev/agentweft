"""one yaml reader, for every file that is a spec.

it lived in the runner's config and read flow.yaml only. the workflow file had
its own reading, one line of `safe_load`, which is how a second file format
ends up with a second set of rules nobody chose.

so it moves here, next to the spec it produces, and both files get the same
one: the same duplicate-key rule, the same failure, the same message.
"""
import yaml


class OrderedLoader(yaml.SafeLoader):
    pass


class Refused(yaml.YAMLError):
    """a refusal of this reader's own, whose message is one line that says
    what is wrong, unlike the parser's."""


KINDS = {dict: "mapping", list: "list", set: "set"}
MERGE = "tag:yaml.org,2002:merge"


def _key(loader, node, deep):
    key = loader.construct_object(node, deep=deep)
    if isinstance(key, (dict, list, set)):
        raise Refused("line " + str(node.start_mark.line + 1) + ": a key"
                      " should be a word or a number, not a "
                      + KINDS[type(key)])
    return key


def _no_dupes(loader, node, deep=False):
    # safe_load quietly keeps the LAST of two identical keys, so a file with
    # two "steps:" blocks loses the first one and the order changes under you
    # with nothing in the output to say why. the same is true of two "agents:"
    # in one phase, which is why this is not the flow file's rule any more.
    own = set()
    for k, v in node.value:
        if k.tag == MERGE:
            # a merged mapping is read first, so its own keys are held to
            # the same rule and it holds each key once
            loader.construct_object(v, deep=deep)
            continue
        key = _key(loader, k, deep)
        if key in own:
            raise Refused("duplicate key: " + str(key))
        own.add(key)
    loader.flatten_mapping(node)
    kept = {}
    for k, v in node.value:
        kept[_key(loader, k, deep)] = (k, v)
    # without this, merges of merges grow by a power at each level
    node.value = list(kept.values())
    return dict((key, loader.construct_object(v, deep=deep))
                for key, (_, v) in kept.items())


OrderedLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_dupes)


# an alias is the one value it names at every place it is named, so a file
# of nine short lines can stand for nine to the ninth values, which a message
# naming one of them would spell out whole
MOST = 100000


def _inside(value):
    return list(value.values()) if isinstance(value, dict) else list(value)


def spelt_out(data):
    """-> (how many values `data` holds with each alias spelt out at every
    place it is named, how many it holds with each named once). a value
    that holds itself counts itself once."""
    size, held, opened, stack = {}, 0, set(), [data]
    while stack:
        value = stack[-1]
        if not isinstance(value, (dict, list)) or id(value) in size:
            stack.pop()
            continue
        if id(value) not in opened:
            opened.add(id(value))
            stack.extend(v for v in _inside(value) if isinstance(
                v, (dict, list)) and id(v) not in opened)
            continue
        stack.pop()
        inside = _inside(value)
        size[id(value)] = 1 + sum(size.get(id(v), 1) for v in inside)
        held += 1 + sum(1 for v in inside if not isinstance(v, (dict, list)))
    return size.get(id(data), 1), max(held, 1)


def read(text):
    """-> whatever the file says. two of one key are refused, and so are
    aliases that add more than MOST values. a key a mapping says itself wins
    over the one a merge (`<<`) brings, and the later of two merges wins, as
    safe_load reads them. a date that is no day, or a number past the digits
    python reads, leaves here as python's own ValueError."""
    try:
        data = yaml.load(text, OrderedLoader)
    except RecursionError:
        raise Refused("nested too deep to read")
    spelt, held = spelt_out(data)
    if spelt - held > MOST:
        raise Refused("aliases that spell out more than " + str(MOST)
                      + " values: too many to read")
    return data


def said(e):
    """-> a yaml error of `read` in one line: this reader's own refusal as
    it is, the parser's as its problem and the line it found it on."""
    if isinstance(e, Refused):
        return str(e)
    mark = getattr(e, "problem_mark", None)
    where = "line " + str(mark.line + 1) + ": " if mark is not None else ""
    return "not yaml: " + where + (getattr(e, "problem", None)
                                   or type(e).__name__)
