// Only an already verified profile with BOTH pinned keys can replace UI metadata.
export const profileClock = (p) => Number(p?.profile_rev || Number(p?.ts || 0) * 1000);
export function canApplyProfile(old, next) {
  return Boolean(old && next && old.username === next.username &&
    old.enc_pub === next.enc_pub && old.sign_pub === next.sign_pub &&
    Number.isFinite(profileClock(next)) && profileClock(next) >= profileClock(old) &&
    typeof next.name === 'string' && next.name.length <= 80 &&
    (!next.avatar_b64 || typeof next.avatar_b64 === 'string' && next.avatar_b64.length <= 200000));
}
