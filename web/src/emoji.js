// Plain Unicode on the wire: animation is a local presentation, never HTML/media.
export const REACTIONS = Object.freeze([
  "👍",
  "❤️",
  "😂",
  "😮",
  "😢",
  "🔥",
  "🙏",
  "👎",
  "🥰",
  "😍",
  "🤣",
  "😭",
  "🤔",
  "🤯",
  "😎",
  "🥳",
  "👏",
  "🙌",
  "🤝",
  "💪",
  "🫶",
  "💯",
  "🎉",
  "✨",
  "🤗",
  "😱",
  "😴",
  "🤩",
  "🥹",
  "😡",
  "🤦",
  "✅",
]);
const segmenter =
  typeof Intl.Segmenter === "function"
    ? new Intl.Segmenter("ru", { granularity: "grapheme" })
    : null;
const emojiCluster =
  /^(?:\p{Extended_Pictographic}|\p{Regional_Indicator}|[0-9#*]\uFE0F?\u20E3)(?:\uFE0F|\p{Emoji_Modifier}|\u200D\p{Extended_Pictographic}|\p{Regional_Indicator})*$/u;
export function emojiOnly(text) {
  if (typeof text !== "string" || text.length > 80 || !segmenter) return [];
  const parts = [...segmenter.segment(text.trim())]
    .map(({ segment }) => segment)
    .filter((part) => !/^\s+$/u.test(part));
  return parts.length > 0 &&
    parts.length <= 3 &&
    parts.every((part) => emojiCluster.test(part))
    ? parts
    : [];
}
export function emojiMotion(emoji) {
  if (["❤️", "🥰", "😍", "🫶", "💜", "💙", "💚", "💛", "🧡"].includes(emoji))
    return "pulse";
  if (["😂", "🤣", "😆", "😅", "😡", "🤯"].includes(emoji)) return "wiggle";
  return "bounce";
}
