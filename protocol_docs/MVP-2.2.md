# MVP 2.2 — Tier 5.4 Data Format Translation

`data_format.encode(mapping, Format.JSON|INI|XML)` returns a one-byte tag (1, 2, 3 respectively) followed by UTF-8 text. `decode` returns (format, mapping); `translate` decodes then encodes in the target format. Maximum envelope 4096 bytes. Use the binary presentation mode to compose with compression and educational XOR; additional wrapper limits apply.

The common model is a dictionary of named sections containing dictionaries of string options. Names match `[A-Za-z_][A-Za-z0-9_.-]*`; DEFAULT is reserved. Values are trimmed single-line strings without control characters or invalid XML characters. Empty strings and sections are supported. JSON uses nested objects, INI uses case-sensitive sections/options without interpolation, XML uses config/section/option elements with name attributes. Duplicate keys and XML DTD/entity declarations are rejected. This is semantic translation, not preservation of formatting, comments, arbitrary JSON types or arbitrary XML trees. No external dependencies. Existing APIs unchanged.

Run `python data_format.py` and `python -m unittest discover -s tests -v`.
