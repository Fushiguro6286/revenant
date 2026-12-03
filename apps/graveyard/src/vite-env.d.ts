/// <reference types="vite/client" />
interface ImportMetaEnv {
  /** "1" (default) reads contracts/fixtures/*; "0" talks to the ritual API. */
  readonly VITE_FIXTURE_MODE?: string;
  /** Base URL of the ritual API when not in fixture mode. Empty = same origin. */
  readonly VITE_API_BASE?: string;
}
interface ImportMeta {
  readonly env: ImportMetaEnv;
}