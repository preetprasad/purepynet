"""Tier 5.4: translate a shared section/string mapping between JSON, INI and XML."""
import configparser
import json
from parser_budget import ParserBudget
import re
from enum import IntEnum
from xml.etree import ElementTree as ET
from dialogue import MAX_PAYLOAD


class Format(IntEnum):
    JSON = 1
    INI = 2
    XML = 3


def _validate(data):
    if not isinstance(data, dict):
        raise ValueError('expected section mapping')
    for section, values in data.items():
        if not isinstance(section, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]*', section) or section == 'DEFAULT':
            raise ValueError('invalid section name')
        if not isinstance(values, dict):
            raise ValueError('expected option mapping')
        for key, value in values.items():
            if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]*', key):
                raise ValueError('invalid option name')
            if not isinstance(value, str) or value != value.strip() or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF or ord(c) in (0xFFFE, 0xFFFF) for c in value):
                raise ValueError('expected single-line trimmed string')
    return data


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


def _ini():
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    parser.optionxform = str
    return parser


def encode(data, format):
    format = Format(format)
    _validate(data)
    if format == Format.JSON:
        text = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    elif format == Format.INI:
        text = '\n'.join('[' + s + ']\n' + ''.join(k + ' = ' + v + '\n' for k, v in options.items()) for s, options in data.items())
    else:
        root = ET.Element('config')
        for s, options in data.items():
            section = ET.SubElement(root, 'section', name=s)
            for k, v in options.items():
                ET.SubElement(section, 'option', name=k).text = v
        text = ET.tostring(root, encoding='unicode')
    wire = bytes([format]) + text.encode('utf-8')
    if len(wire) > MAX_PAYLOAD:
        raise ValueError('format envelope too large')
    return wire


def decode(wire):
    if not isinstance(wire, bytes):
        raise TypeError('wire must be bytes')
    if not 1 <= len(wire) <= MAX_PAYLOAD:
        raise ValueError('invalid format envelope length')
    format = Format(wire[0])
    text = wire[1:].decode('utf-8')
    try:
        if format == Format.JSON:
            data = ParserBudget(max_bytes=MAX_PAYLOAD).loads(wire[1:], object_pairs_hook=_pairs)
        elif format == Format.INI:
            if re.search(r'^\s*\[DEFAULT\]', text, re.M):
                raise ValueError('defaults unsupported')
            parser = _ini()
            parser.read_string(text)
            if parser.defaults():
                raise ValueError("defaults unsupported")
            data = {s: dict(parser.items(s)) for s in parser.sections()}
        else:
            if '<!' in text:
                raise ValueError('XML declarations of entities, DTDs and comments unsupported')
            root = ET.fromstring(text)
            if root.tag != 'config' or root.attrib or (root.text or '').strip():
                raise ValueError('invalid XML root')
            data = {}
            for section in root:
                if section.tag != 'section' or set(section.attrib) != {'name'} or (section.text or '').strip() or (section.tail or '').strip():
                    raise ValueError('invalid XML section')
                name = section.attrib['name']
                if name in data:
                    raise ValueError('duplicate section')
                options = data[name] = {}
                for option in section:
                    if option.tag != 'option' or set(option.attrib) != {'name'} or len(option) or (option.tail or '').strip():
                        raise ValueError('invalid XML option')
                    key = option.attrib['name']
                    if key in options:
                        raise ValueError('duplicate option')
                    options[key] = option.text or ''
    except (configparser.Error, ET.ParseError, RecursionError) as exc:
        raise ValueError('invalid document') from exc
    return format, _validate(data)


def translate(wire, target):
    return encode(decode(wire)[1], target)


if __name__ == '__main__':
    data = {'network': {'host': 'localhost', 'port': '8080'}}
    wire = encode(data, Format.JSON)
    for target in Format:
        wire = translate(wire, target)
        assert decode(wire) == (target, data)
        print(target.name, wire[1:].decode())
