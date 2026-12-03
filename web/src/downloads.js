// Published release assets, not copies of the installers in the static site.
// Keep links pinned to a release so a future rename does not break downloads.
export const installers = [
  {
    platform: "Android",
    format: "APK",
    version: "0.9.2",
    size: "116 МБ",
    url: "https://github.com/marinaeska0619-oss/catchat/releases/download/catchat-downloads-v1/CatChat_0.9.2.apk",
  },
  {
    platform: "Windows",
    format: "EXE",
    version: "0.9.2",
    size: "42 МБ",
    url: "https://github.com/marinaeska0619-oss/catchat/releases/download/catchat-downloads-v1/CatChat_0.9.2_Setup.exe",
  },
];

export function downloadsHTML() {
  return `<section class="app-downloads" aria-label="Скачать CatChat"><h3>Скачать CatChat</h3><div class="download-links">${installers
    .map(
      (item) =>
        `<a class="installer-link" href="${item.url}" target="_blank" rel="noopener noreferrer" aria-label="Скачать для ${item.platform}"><strong>↓ ${item.platform}</strong><span>${item.format} · ${item.version} · ≈ ${item.size}</span></a>`,
    )
    .join("")}</div></section>`;
}
