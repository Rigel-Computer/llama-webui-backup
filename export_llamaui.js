// export_llamaui.js
// Paste into the browser console (F12 → Console) on the llama.cpp WebUI page.
// Downloads all data from the IndexedDB database "LlamaUi" as a JSON file.
// Binary attachments (e.g. images) are not included.
//
// Read the code before pasting it: it only reads the local database and
// saves a file. It sends nothing over the network.
// Chromium browsers may ask you to type "allow pasting" first - that warning is right
// in general: never paste console code you do not understand.
(async () => {
   const db = await new Promise((res, rej) => {
      const r = indexedDB.open("LlamaUi");
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
   });
   const out = {};
   for (const name of db.objectStoreNames) {
      out[name] = await new Promise((res, rej) => {
         const r = db.transaction(name).objectStore(name).getAll();
         r.onsuccess = () => res(r.result);
         r.onerror = () => rej(r.error);
      });
   }
   const blob = new Blob([JSON.stringify(out, null, 2)], {
      type: "application/json",
   });
   const a = Object.assign(document.createElement("a"), {
      href: URL.createObjectURL(blob),
      download: `llamaui-${new Date().toISOString().slice(0, 19).replace(/:/g, "-")}.json`,
   });
   a.click();
})();
