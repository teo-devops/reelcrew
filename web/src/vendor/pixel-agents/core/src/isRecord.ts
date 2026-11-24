// SPDX-License-Identifier: MIT
// Vendorizado de pixel-agents-hq/pixel-agents@4dd14d612fd3 (core/src/isRecord.ts).
// Copyright (c) 2026 Pablo De Lucca. Ver web/src/vendor/pixel-agents/LICENSE y THIRD_PARTY_NOTICES.md.
/** A JSON object: not null, not an array. The one guard for "an object off the wire or a file". */
export const isRecord = (value: unknown): value is Record<string, unknown> =>
  !!value && typeof value === 'object' && !Array.isArray(value);
