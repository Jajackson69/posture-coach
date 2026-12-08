// Fill in from Supabase: Project Settings → API. The publishable key is meant to be public:
// with the storage policy in README.md it can only ADD study files, never read them.
// Leave empty to test without uploads (the data is then only offered as a download).
export const SUPABASE_URL = "https://nmeydmpunxihgqydbyty.supabase.co";
export const SUPABASE_KEY = "sb_publishable_1SzCIFuLn1tqyV3Yj5L9Zw_S0Dol9SE";
export const BUCKET = "sessions";
export const UPLOAD_EVERY = 300; // seconds between uploads during a session

// Shown at the end of a study session; the code question (entry id) is filled in for the student
export const QUESTIONNAIRE_URL = "https://docs.google.com/forms/d/e/1FAIpQLSflAdHTXo5b7pWNp5mijW7oSkpRrQ2lKcHPFgnAURqe171AAQ/viewform";
export const QUESTIONNAIRE_CODE_ENTRY = "entry.1292062007";
