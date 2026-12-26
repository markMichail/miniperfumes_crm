import { reactive } from "vue";

const STORAGE_KEY = "mp_crm_v2_offline_drafts";

function readAll() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export const draftState = reactive({
  drafts: readAll(),
});

function persist() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(draftState.drafts));
  } catch {
    // Ignore storage quota errors gracefully
  }
}

export function saveFormDraft(formType, data) {
  draftState.drafts[formType] = {
    formType,
    updatedAt: new Date().toISOString(),
    ...data,
  };
  persist();
}

export function getFormDraft(formType) {
  return draftState.drafts[formType] || null;
}

export function clearFormDraft(formType) {
  delete draftState.drafts[formType];
  persist();
}

export function listSavedDrafts() {
  return Object.values(draftState.drafts).sort((a, b) =>
    String(b.updatedAt || "").localeCompare(String(a.updatedAt || ""))
  );
}
