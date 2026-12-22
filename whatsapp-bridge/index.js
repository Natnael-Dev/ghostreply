// Thin WhatsApp connection layer.
// All "thinking" (RAG, LLM, STT, TTS, vision) happens in the Python backend.
// This file only: receives direct messages, forwards them, sends back the reply.
// Logs carry event names and error messages only, never message text or contacts.

const { Client, LocalAuth } = require("whatsapp-web.js");
const qrcode = require("qrcode-terminal");
const axios = require("axios");
const path = require("path");
const { startBridgeApi } = require("./bridge_api");
const { isDirectChat, messageType, shouldSkip, buildPayload } = require("./message");

// Load the SAME .env file the Python backend uses, from the project root
// (one level up from whatsapp-bridge/).
require("dotenv").config({ path: path.resolve(__dirname, "..", ".env") });

const BRIDGE_API_TOKEN = process.env.BRIDGE_API_TOKEN;
if (!BRIDGE_API_TOKEN) {
  console.error("BRIDGE_API_TOKEN is not set. Add it to the project .env file and start again.");
  process.exit(1);
}

const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:8000/webhook";
const ALLOWED_CONTACTS = (process.env.ALLOWED_CONTACTS || "")
  .split(",")
  .map((c) => c.replace(/\D/g, ""))
  .filter(Boolean);
const REPLY_DELAY_MIN_MS = 2500;
const REPLY_DELAY_MAX_MS = 6000;

const puppeteerConfig = {
  headless: true,
  args: [
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--no-first-run",
    "--no-zygote",
  ],
};
if (process.env.PUPPETEER_EXECUTABLE_PATH) {
  // Only override if you explicitly set this — otherwise puppeteer uses its own bundled Chromium.
  puppeteerConfig.executablePath = process.env.PUPPETEER_EXECUTABLE_PATH;
}

const client = new Client({
  authStrategy: new LocalAuth(),
  puppeteer: puppeteerConfig,
});

function exitForRestart(event) {
  console.error(`WhatsApp ${event}. Exiting so the process manager can restart the bridge.`);
  process.exit(1);
}

// Some contacts arrive as an opaque "@lid" privacy id. Resolve it to a phone
// number so ALLOWED_CONTACTS only ever needs to list phone numbers.
async function resolveNumber(msg) {
  const fallback = msg.from.split("@")[0];
  if (!msg.from.endsWith("@lid")) return fallback;
  try {
    const contact = await msg.getContact();
    return String(contact?.number || "").replace(/\D/g, "") || fallback;
  } catch (err) {
    console.error("Could not resolve @lid contact:", err.message);
    return fallback;
  }
}

async function downloadMediaSafely(msg, type) {
  try {
    const media = await msg.downloadMedia();
    if (media && media.data) return media;
    console.error(`Media download returned no data (type=${type}).`);
  } catch (err) {
    console.error(`Media download failed (type=${type}):`, err.message);
  }
  return null;
}

// Look busy for a human-like pause before the reply goes out.
async function sendReplyWithTyping(msg, text) {
  const chat = await msg.getChat();
  await chat.sendStateTyping();
  const delay = REPLY_DELAY_MIN_MS + Math.random() * (REPLY_DELAY_MAX_MS - REPLY_DELAY_MIN_MS);
  await new Promise((resolve) => setTimeout(resolve, delay));
  await client.sendMessage(msg.from, text);
}

// Tell the backend so the owner sees it. The bridge never retries a send itself.
async function reportFailedSend(payload, replyText) {
  const { from, number, body } = payload;
  await axios.post(new URL("/send-failed", BACKEND_URL).href, { from, number, body, reply_text: replyText }, {
    timeout: 30000,
    headers: { "x-bridge-token": BRIDGE_API_TOKEN },
  });
}

async function handleMessage(msg) {
  if (!isDirectChat(msg)) return;

  const number = await resolveNumber(msg);
  if (ALLOWED_CONTACTS.length > 0 && !ALLOWED_CONTACTS.includes(number)) return;

  const type = messageType(msg);
  if (shouldSkip(type, msg.body)) return;

  const media = type === "voice" || type === "image" ? await downloadMediaSafely(msg, type) : null;
  const payload = buildPayload(msg, { number, type, media });

  const { data } = await axios.post(BACKEND_URL, payload, {
    timeout: 180000,
    headers: { "x-bridge-token": BRIDGE_API_TOKEN },
  });

  if (data.action === "send" && data.reply_text) {
    try {
      await sendReplyWithTyping(msg, data.reply_text);
    } catch (err) {
      console.error("Automatic reply failed:", err.message);
      await reportFailedSend(payload, data.reply_text);
    }
  } else if (data.action === "hold") {
    console.log("Reply held for owner approval.");
  }
}

client.on("qr", (qr) => {
  console.log("Scan this QR code with WhatsApp > Linked devices:");
  qrcode.generate(qr, { small: true });
});

client.on("ready", () => {
  console.log("WhatsApp bridge is ready.");
  startBridgeApi(client);
});

client.on("auth_failure", () => exitForRestart("auth failed"));
client.on("disconnected", () => exitForRestart("disconnected"));

client.on("message", async (msg) => {
  try {
    await handleMessage(msg);
  } catch (err) {
    console.error("Error handling message:", err.message);
  }
});

client.initialize().catch((err) => {
  console.error("Failed to start WhatsApp client:", err.message);
  process.exit(1);
});
