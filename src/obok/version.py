"""Release metadata shared by the calibre plugin and the standalone Kobo reader."""

PLUGIN_NAME = 'Keybo'
VERSION = (1, 0, 0)

if (not isinstance(VERSION, tuple) or len(VERSION) != 3 or
        any(type(part) is not int or part < 0 for part in VERSION)):
    raise ValueError('VERSION must be a tuple of three non-negative integers')

__version__ = '.'.join(map(str, VERSION))
