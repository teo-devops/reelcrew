// SPDX-License-Identifier: MIT
// Vendorizado de pixel-agents-hq/pixel-agents@4dd14d612fd3 (core/src/localId.ts).
// Copyright (c) 2026 Pablo De Lucca. Ver web/src/vendor/pixel-agents/LICENSE y THIRD_PARTY_NOTICES.md.
/**
 * A fresh id minted on this machine: `prefix`, the time in base 36, `separator`, then
 * `randomChars` random base-36 characters (all of Math.random's when omitted). Not
 * crypto.randomUUID(): undefined on plain-http LAN origins (no secure context).
 */
export const newLocalId = (prefix: string, randomChars?: number, separator = ''): string =>
  `${prefix}${Date.now().toString(36)}${separator}${Math.random()
    .toString(36)
    .slice(2, randomChars === undefined ? undefined : 2 + randomChars)}`;
