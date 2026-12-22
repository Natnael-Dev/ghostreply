const test = require("node:test");
const assert = require("node:assert/strict");
const { isDirectChat, messageId, messageType, shouldSkip, buildPayload } = require("../message");

test("isDirectChat accepts phone and privacy ids only", () => {
  assert.equal(isDirectChat({ from: "15550100001@c.us", fromMe: false }), true);
  assert.equal(isDirectChat({ from: "000000000000001@lid", fromMe: false }), true);
  assert.equal(isDirectChat({ from: "15550100002-160@g.us", fromMe: false }), false);
  assert.equal(isDirectChat({ from: "status@broadcast", fromMe: false }), false);
  assert.equal(isDirectChat({ from: "000000000000000000@newsletter", fromMe: false }), false);
  assert.equal(isDirectChat({ from: "15550100001@c.us", fromMe: true }), false);
});

test("messageId falls back from _serialized to $1 to id", () => {
  assert.equal(messageId({ id: { _serialized: "a", $1: "b", id: "c" } }), "a");
  assert.equal(messageId({ id: { $1: "b", id: "c" } }), "b");
  assert.equal(messageId({ id: { id: "c" } }), "c");
  assert.equal(messageId({}), "");
});

test("messageType maps WhatsApp types to bridge types", () => {
  assert.equal(messageType({ type: "chat", hasMedia: false }), "text");
  assert.equal(messageType({ type: "ptt", hasMedia: true }), "voice");
  assert.equal(messageType({ type: "audio", hasMedia: true }), "voice");
  assert.equal(messageType({ type: "image", hasMedia: true }), "image");
  assert.equal(messageType({ type: "video", hasMedia: true }), "other");
  assert.equal(messageType({ type: "document", hasMedia: true }), "other");
  assert.equal(messageType({ type: "sticker", hasMedia: true }), "other");
  assert.equal(messageType({ type: "location", hasMedia: false }), "other");
  assert.equal(messageType({ type: "vcard", hasMedia: false }), "other");
});

test("shouldSkip drops only empty text messages", () => {
  assert.equal(shouldSkip("text", ""), true);
  assert.equal(shouldSkip("text", "hi"), false);
  assert.equal(shouldSkip("voice", ""), false);
  assert.equal(shouldSkip("image", ""), false);
  assert.equal(shouldSkip("other", ""), false);
});

test("buildPayload returns exactly the backend fields", () => {
  const msg = {
    id: { _serialized: "false_15550100001@c.us_ABC" },
    from: "15550100001@c.us",
    body: "hello",
    timestamp: 170,
    isForwarded: true,
    hasQuotedMsg: false,
    links: [{ link: "https://example.com", isSuspicious: false }],
  };
  assert.deepEqual(buildPayload(msg, { number: "15550100001", type: "text" }), {
    id: "false_15550100001@c.us_ABC",
    from: "15550100001@c.us",
    number: "15550100001",
    body: "hello",
    type: "text",
    media_base64: null,
    mimetype: null,
    timestamp: 170,
    is_forwarded: true,
    is_quoted: false,
    has_link_preview: true,
  });
});

test("buildPayload carries downloaded media and nulls missing fields", () => {
  const msg = { id: { id: "x" }, from: "000000000000001@lid", timestamp: 1, body: "" };
  const withMedia = buildPayload(msg, {
    number: "15550100001",
    type: "voice",
    media: { data: "AAAA", mimetype: "audio/ogg; codecs=opus" },
  });
  assert.equal(withMedia.media_base64, "AAAA");
  assert.equal(withMedia.mimetype, "audio/ogg; codecs=opus");
  assert.equal(withMedia.type, "voice");

  const failed = buildPayload(msg, { number: "15550100001", type: "image", media: null });
  assert.equal(failed.type, "image");
  assert.equal(failed.media_base64, null);
  assert.equal(failed.mimetype, null);
  assert.equal(failed.is_forwarded, false);
  assert.equal(failed.is_quoted, false);
  assert.equal(failed.has_link_preview, false);
});
