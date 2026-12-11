"""Recognize documentation-only edits while retaining measured header bytes."""
import re

# Quoted literals are alternatives before comments, so a string containing
# comment markers remains part of the compared declaration text.
_C_PART = re.compile(rb'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|/\*.*?\*/|//[^\r\n]*', re.S)


def same_header_declarations(path, measured, current):
    """Require every byte outside C comments to stay identical.

    Limit this exception to public headers. Reject line splicing and __LINE__
    because then moving a comment can affect the program. This is not an
    exception for changed declarations, literals, macros or numerical code.
    """
    if not path.startswith('include/') or not path.endswith('.h'):
        return False
    for raw in (measured, current):
        if b'__LINE__' in raw or b'\\\n' in raw or b'\\\r\n' in raw:
            return False
    def declarations(raw):
        return _C_PART.sub(lambda match: b' ' if match[0].startswith((b'/*', b'//')) else match[0], raw)
    return declarations(measured) == declarations(current)
