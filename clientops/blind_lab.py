"""Local, opt-in functional repair lab. Only pinned data enters the offline worker."""

import base64
import hashlib
from pathlib import Path

from .repo_sandbox import execute

CACHE = Path(__file__).resolve().parents[1] / ".tools/lab36"
TARGETS = {
    "bytes-3.1.0": (
        "3.1.0",
        "visionmedia/bytes.js",
        "49ac709cb210af60e35957c069bb2cd07f335cfd",
        "0b09645f3817469ba5d8b7047a54db6dd431586a2c670ea8d8c31c7880f1ef08",
        {
            "test/byte-format.js": "a87cd9116d1a09ee872132846caa7b530f134e14a2337f84c04104a701c95b41",
            "test/byte-parse.js": "b33a0d5828c92a412ba9d725bcc35568d70ab69f46087bce70079bcfbd31de31",
            "test/bytes.js": "c7ae3a28b8d6a90e913944d071c91f2283f072134cecc5d858978c07e34d13e6",
        },
    ),
    "postgres-date-1.0.4": (
        "1.0.4",
        "bendrucker/postgres-date",
        "1b6c45f03ea18cff85494d294d2a4af6c8144f4b",
        "a3ec39cb1b0150037b614f535119e0ca726d2fb0ab107783888a36d8e2a466b3",
        {"test.js": "d704410aeac05a3894a81698333379ce90788bf6791bd6ec2b034a4d158d7f0b"},
    ),
    "ms": (
        "2.1.3",
        "vercel/ms",
        "1c6264b795492e8fdecbc82cb8802fcfbfc08d26",
        "e5f0b6a946a9b2b356a28557728410717df54ea2f599edb619f9839df6b7b0e9",
        {"tests.js": "0f53ac6af9f789d05c724bcd09d2d01488381a199f5706348b40ffa927e55d4a"},
    ),
    "bytes": (
        "3.1.2",
        "visionmedia/bytes.js",
        "9ddc13b6c66e0cb293616fba246e05db4b6cef4d",
        "893fcbbbe962dc00e40dc2e4b20e76e92d874dd257345003c6575d940e91a37f",
        {
            "test/byte-format.js": "fc25012ee4ed7b2c24cdf2d4a6b5244603815f0ee2c8c611544e6574de039f63",
            "test/byte-parse.js": "638dfa22d1762edaa1e350d198ea8406a35a1d90e2c79f9630de576aecfef5e1",
            "test/bytes.js": "05fc3de4d882bfbdd420814fa836a04d7b3ddf2ab9c3310b83cb2ca57fbd2167",
        },
    ),
    "postgres-date": (
        "1.0.7",
        "bendrucker/postgres-date",
        "edbfe6e2e603c869215e8b98144bf6de2f6ffa50",
        "9a09e3ec0775237576b1f6ff0fba0ed6171235aeded635a42c174b517e34cb1a",
        {"test.js": "d704410aeac05a3894a81698333379ce90788bf6791bd6ec2b034a4d158d7f0b"},
    ),
}


def read_pinned(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Release digest mismatch")
    return raw.decode()


def inputs(name):
    _, _, _, digest, tests = TARGETS[name]
    source = read_pinned(CACHE / name / "index.js", digest)
    files = {}
    for path, sha in tests.items():
        code = read_pinned(CACHE / name / path, sha)
        # Adapt only legacy test APIs, preserving each upstream assertion.
        if name.startswith("postgres-date"):
            code = code.replace(
                "require('tape')",
                "(name,fn)=>require('node:test')(name,()=>fn({equal:require('node:assert/strict').equal,end(){}}))",
            )
        else:
            code = "const {describe,it}=require('node:test');\n" + code
            if name == "ms":
                code = code.replace(
                    "expect = require('expect.js');",
                    """const a=require('node:assert/strict');
global.expect=x=>({to:{be:y=>a.equal(x,y),throwError:()=>a.throws(x),not:{throwError:()=>a.doesNotThrow(x)}}});""",
                )
        files[path if "/" in path else "upstream.test.js"] = code
    return source, files


def properties(name, hidden=False):
    if name == "ms":
        units = [1000, 60000, 3600000, 86400000]
        offsets = [-1, 0, 1, 499, 500, 501] if not hidden else [-250, -50, 50, 250, 750]
        return [
            f"grammar({sign * (unit + unit // 2 + offset)})"
            for unit in units
            for sign in (1, -1)
            for offset in offsets
        ]
    if name.startswith("bytes"):
        return [
            f"group({n},{places},'{separator}')"
            for n in (
                [1, 1025, 1234567, 987654321, -1234567]
                if not hidden
                else [17, 7777, 10000001, -90321123]
            )
            for places in ([2, 4, 6] if not hidden else [3, 5, 8])
            for separator in [",", " "]
        ]
    return [
        f"calendar('{year:04d}-{date}{zone}')"
        for year in (
            [1, 4, 99, 100, 1970, 2000, 2024] if not hidden else [8, 12, 72, 96, 400, 2020]
        )
        for date in ["01-01 00:15:00", "12-31 23:55:00"]
        + (["02-29 12:00:00"] if year % 4 == 0 and year != 100 else [])
        for zone in ["+00", "-04", "+05:30"]
    ]


RULES = {
    "ms": """function grammar(value){
 const text=subject(value,{long:true});
 const match=/^(-?\\d+) (second|minute|hour|day)(s?)$/.exec(text);
 assert.ok(match,text);
 assert.equal(match[1],subject(value).slice(0,-1));
 assert.equal(match[3],Math.abs(Number(match[1]))===1?'':'s');
}""",
    "bytes": """function group(value,decimalPlaces,thousandsSeparator){
 const options={unit:'KB',decimalPlaces,fixedDecimals:true};
 const plain=subject.format(value,options);
 const actual=subject.format(value,{...options,thousandsSeparator});
 const [integer,fraction]=plain.split('.');
 const grouped=Number(integer).toLocaleString('en-US').replaceAll(',',thousandsSeparator);
 assert.equal(actual,grouped+'.'+fraction);
}""",
    "postgres-date": """function calendar(input){
 const iso=input.replace(' ','T').replace(/([+-]\\d\\d)$/, '$1:00');
 assert.equal(subject(input).toISOString(),new Date(iso).toISOString());
}""",
}


def family(name):
    return TARGETS[name][1].split("/")[-1].removesuffix(".js")


def rule(name):
    return RULES[family(name)]


def specification(name):
    return {
        "ms": "In long duration formatting, the displayed number must match short formatting. Positive or negative one takes a singular unit. Other numbers use the plural.",
        "bytes": "In byte formatting, thousands grouping applies only to the integer part of a number. Preserve all fractional digits and the unit suffix.",
        "postgres-date": "A PostgreSQL timestamp must identify the same instant as the corresponding ISO timestamp.",
    }[family(name)]


def suite(name, cases):
    return {
        "property.test.js": "const subject=require('./index.js'), assert=require('node:assert/strict');\n"
        + rule(name)
        + "\n"
        + ";\n".join(cases)
        + ";\n"
    }


def check(source, files):
    encoded = {
        k: base64.b64encode(v.encode()).decode() for k, v in {"index.js": source, **files}.items()
    }
    return execute(encoded, "node")
