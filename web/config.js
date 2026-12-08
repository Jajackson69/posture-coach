// Fill in from Supabase: Project Settings → API. The publishable key is meant to be public:
// with the storage policy in README.md it can only ADD study files, never read them.
// Leave empty to test without uploads (the data is then only offered as a download).
export const SUPABASE_URL = "";
export const SUPABASE_KEY = "";
export const BUCKET = "sessions";
export const UPLOAD_EVERY = 300; // seconds between uploads during a session
