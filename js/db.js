// Tiny IndexedDB store. Records are append-only: a mistake is "voided" with a reason, never deleted or edited.
const DB = "haccp-kitchen-log", VER = 1;
let dbp;
function open() {
  if (dbp) return dbp;
  dbp = new Promise((res, rej) => {
    const r = indexedDB.open(DB, VER);
    r.onupgradeneeded = () => {
      const d = r.result;
      if (!d.objectStoreNames.contains("records")) d.createObjectStore("records", { keyPath: "id" }).createIndex("date", "date");
      if (!d.objectStoreNames.contains("kv")) d.createObjectStore("kv");
    };
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
  return dbp;
}
async function tx(store, mode, fn) {
  const d = await open();
  return new Promise((res, rej) => {
    const t = d.transaction(store, mode), s = t.objectStore(store), out = fn(s);
    t.oncomplete = () => res(out && "result" in out ? out.result : out);
    t.onerror = () => rej(t.error);
  });
}
export const getAll = () => tx("records", "readonly", s => s.getAll());
export const put = rec => tx("records", "readwrite", s => s.put(rec));
export const getKV = key => tx("kv", "readonly", s => s.get(key));
export const setKV = (key, val) => tx("kv", "readwrite", s => s.put(val, key));
export async function clearAll() {
  await tx("records", "readwrite", s => s.clear());
  await tx("kv", "readwrite", s => s.clear());
}
export async function persist() {
  try { return navigator.storage && navigator.storage.persist ? await navigator.storage.persist() : false; } catch { return false; }
}
// New records are added rather than silently replacing an existing ID.
export const add = rec => tx("records", "readwrite", s => s.add(rec));
