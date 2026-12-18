"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const dsl = require("./dsl");

test("flags unknown keywords", () => {
    const findings = dsl.analyze("SUITE: X\nNOTAKEYWORD: nope\n");
    assert.equal(findings.length, 1);
    assert.match(findings[0].message, /Unknown keyword 'NOTAKEYWORD'/);
});

test("flags GET without a path", () => {
    const findings = dsl.analyze("TEST: T\n  GET:\n");
    assert.ok(findings.some((item) => /GET requires a path/.test(item.message)));
});

test("flags REQUEST without method and path", () => {
    const findings = dsl.analyze("TEST: T\n  REQUEST: GET\n");
    assert.ok(findings.some((item) => /REQUEST must be in the form/.test(item.message)));
});

test("accepts HEAD and REQUEST OPTIONS", () => {
    const findings = dsl.analyze(`TEST: Cors
  HEAD: /x
  REQUEST: OPTIONS /cors
  EXPECT: status == 200
`);
    assert.equal(findings.length, 0);
});

test("flags OPTIONS inside a TEST as HTTP-method confusion", () => {
    const findings = dsl.analyze(`TEST: Cors
  OPTIONS: /cors
`);
    assert.ok(findings.some((item) => /REQUEST: OPTIONS/.test(item.message)));
});

test("flags unknown SETUP names", () => {
    const findings = dsl.analyze("TEST: A\n  GET: /x\nSETUP: Missing\n");
    assert.ok(findings.some((item) => /Unknown SETUP test 'Missing'/.test(item.message)));
});

test("flags unknown DEPENDS names", () => {
    const findings = dsl.analyze("TEST: A\nDEPENDS: Missing\n  GET: /x\n");
    assert.ok(findings.some((item) => /Unknown DEPENDS test 'Missing'/.test(item.message)));
});

test("accepts SETUP names from extraTestNames", () => {
    const findings = dsl.analyze("TEST: A\nSETUP: Imported\n  GET: /x\n", {
        extraTestNames: ["Imported"],
    });
    assert.equal(findings.filter((item) => /SETUP/.test(item.message)).length, 0);
});

test("does not treat JSON keys as keywords", () => {
    const findings = dsl.analyze(`TEST: A
  POST: /x
  BODY: {
    "name": "Jane"
  }
  EXPECT: status == 201
`);
    assert.equal(findings.length, 0);
});

test("findTestNameAt walks up to the nearest TEST", () => {
    const text = "TEST: One\n  GET: /a\nTEST: Two\n  GET: /b\n";
    assert.equal(dsl.findTestNameAt(text, 1).name, "One");
    assert.equal(dsl.findTestNameAt(text, 3).name, "Two");
});

test("accepts current DSL keywords including FILE GRAPHQL EXAMPLES SKIP ONLY QUARANTINE", () => {
    const findings = dsl.analyze(`SUITE: Demo
FOLLOW-REDIRECTS: false
SUITE-SETUP: Login
TEST: Login
  POST: /login
  EXPECT: status == 200
TEST: Upload
SKIP: later
ONLY:
QUARANTINE: flake
EXAMPLES:
  name,email
  Jane,jane@example.com
  POST: /upload
  FILE: avatar FROM ./a.jpg
  GRAPHQL: {"query": "{ user { id } }"}
  EXPECT: status == 200
`);
    assert.equal(findings.length, 0);
});

test("does not flag EXAMPLES table rows as invalid lines", () => {
    const findings = dsl.analyze(`TEST: Create
EXAMPLES:
  name,email
  Jane,jane@example.com
  GET: /x
`);
    assert.equal(findings.length, 0);
});

test("accepts HELPER blocks for SUITE-SETUP", () => {
    const findings = dsl.analyze(`HELPER: Login
  POST: /login
SUITE-SETUP: Login
TEST: A
  GET: /x
`);
    assert.equal(findings.length, 0);
});

test("flags DEPENDS on a HELPER", () => {
    const findings = dsl.analyze(`HELPER: Login
  POST: /login
SUITE-SETUP: Login
TEST: A
DEPENDS: Login
  GET: /x
`);
    assert.ok(findings.some((item) => /HELPER, not a primary TEST/.test(item.message)));
});

test("accepts SUITE-SETUP hyphenated form", () => {
    const findings = dsl.analyze("SUITE-SETUP: Missing\nTEST: A\n  GET: /x\n");
    assert.ok(findings.some((item) => /Unknown SUITE-SETUP test 'Missing'/.test(item.message)));
});

test("rejects space-separated keywords", () => {
    const findings = dsl.analyze("SUITE SETUP: Missing\nTEST: A\n  GET: /x\n");
    assert.ok(findings.some((item) => /Keywords cannot contain spaces; use SUITE-SETUP/.test(item.message)));
});

test("suggests closest known keyword for spaced typos", () => {
    const findings = dsl.analyze("FOLLO REDIRECTS: true\nTEST: A\n  GET: /x\n");
    assert.ok(findings.some((item) => /did you mean FOLLOW-REDIRECTS/.test(item.message)));
});

test("BODY form is not treated as JSON", () => {
    const findings = dsl.analyze(`TEST: A
  POST: /x
  BODY: form username=Jane
  EXPECT: status == 200
`);
    assert.equal(findings.length, 0);
});

test("allows ${var} as a bare JSON value in BODY but not in HEADERS", () => {
    const body = dsl.analyze('TEST: T\n  POST: /x\n  BODY: {"days": ${days}, "s": "${days}"}\n');
    assert.ok(!body.some((item) => /Invalid JSON/.test(item.message)));
    const broken = dsl.analyze('TEST: T\n  POST: /x\n  BODY: {"days": ${days},}\n');
    assert.ok(broken.some((item) => /Invalid JSON/.test(item.message)));
    const headers = dsl.analyze('HEADERS: {"X-Days": ${days}}\nTEST: T\n  GET: /x\n');
    assert.ok(headers.some((item) => /Invalid JSON/.test(item.message)));
});

test("accepts COOKIE and CLEAR-COOKIES", () => {
    const findings = dsl.analyze(
        "SUITE: S\nCOOKIE: theme=dark\nTEST: T\n  GET: /x\n  COOKIE: sid=1 PATH /\n  CLEAR-COOKIES:\n  EXPECT: cookie sid httponly\n",
    );
    assert.deepEqual(findings, []);
});

test("understands helper parameters, SETUP lists, RUN and HOOK", () => {
    const text = [
        "SUITE: S",
        "HOOK: fixtures.reset_database()",
        "HELPER: Fresh database",
        "  POST: /reset",
        "HELPER: Sign in (username, password)",
        "  POST: /login",
        "TEST: Create user (admin)",
        "  GET: /x",
        "TEST: T",
        "HOOK: token = fixtures.make_token(${user})",
        'SETUP: Fresh database, Sign in("a", password="b, c")',
        "TEARDOWN: Create user (admin)",
        "EXAMPLES: FROM GET /users/filters $.roles[*].value AS role",
        '  RUN: Sign in("x", "y")',
        "  GET: /users",
        "",
    ].join("\n");
    assert.deepEqual(dsl.analyze(text), []);
    assert.ok(dsl.collectTestNames(text).includes("Sign in"));
});

test("flags unknown names in SETUP lists and RUN", () => {
    const text = 'SUITE: S\nHELPER: A\n  GET: /a\nTEST: T\nSETUP: A, Nope("x")\n  RUN: Missing()\n  RUN: A, A\n';
    const messages = dsl.analyze(text).map((item) => item.message);
    assert.ok(messages.includes("Unknown SETUP test 'Nope'"), messages.join("\n"));
    assert.ok(messages.includes("Unknown RUN test 'Missing'"), messages.join("\n"));
    assert.ok(messages.some((m) => /RUN takes one HELPER/.test(m)), messages.join("\n"));
});

test("accepts keywords that take no value without a colon", () => {
    const text = "SUITE: S\nCLEAR-COOKIES\nTEST: T\nSKIP\nONLY\nQUARANTINE\n  GET: /a\n  CLEAR-COOKIES\n  RUN: Missing\n  EXPECT: status == 200\n";
    const messages = dsl.analyze(text).map((item) => item.message);
    assert.deepEqual(messages, ["Unknown RUN test 'Missing'"]);
    assert.ok(dsl.analyze("SUITE: S\nTEST: T\n  GET\n").some((item) => /Invalid line/.test(item.message)));
});
