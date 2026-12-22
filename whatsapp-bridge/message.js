// Pure helpers for incoming WhatsApp messages. No I/O and no logging, so the
// direct-chat filter and payload shape can be unit-tested without a browser.

const VOICE_TYPES = ["ptt", "audio"];
const OTHER_TYPES = ["location", "vcard", "multi_vcard"];

// Direct chats only: phone-number ids (@c.us) and privacy ids (@lid).
// Groups (@g.us), status@broadcast, newsletters and our own messages are refused.
function isDirectChat(msg) {
  if (msg.fromMe) return false;
  const from = String(msg.from || "");
  return from.endsWith("@c.us") || from.endsWith("@lid");
}

function messageId(msg) {
  const id = msg.id || {};
  return id._serialized || id.$1 || id.id || "";
}

function messageType(msg) {
  if (VOICE_TYPES.includes(msg.type)) return "voice";
  if (msg.type === "image") return "image";
  if (msg.hasMedia || OTHER_TYPES.includes(msg.type)) return "other";
  return "text";
}

// Only a text message with no body has nothing for the agent to answer.
function shouldSkip(type, body) {
  return type === "text" && !body;
}

// `media` is the result of msg.downloadMedia() or null (not downloaded, or failed).
function buildPayload(msg, { number, type, media = null }) {
  return {
    id: messageId(msg),
    from: msg.from,
    number,
    body: msg.body || "",
    type,
    media_base64: media ? media.data : null,
    mimetype: media ? media.mimetype : null,
    timestamp: msg.timestamp,
    is_forwarded: Boolean(msg.isForwarded),
    is_quoted: Boolean(msg.hasQuotedMsg),
    has_link_preview: Array.isArray(msg.links) && msg.links.length > 0,
  };
}

module.exports = { isDirectChat, messageId, messageType, shouldSkip, buildPayload };
