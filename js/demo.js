// Demo kitchen with 30 days of realistic records (including a few failures with corrective actions).
import { DEFAULT_SETUP, isoDate } from "./config.js";

export function demoData() {
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const pick = a => a[Math.floor(rnd() * a.length)];
  const setup = structuredClone(DEFAULT_SETUP);
  Object.assign(setup, {
    business: "The Harbour Kitchen (demo)", address: "1 Quay Street, Galway", manager: "Aoife Murphy",
    staff: [{ id: "s1", name: "Aoife Murphy", role: "Head chef" }, { id: "s2", name: "Tomasz Nowak", role: "Chef de partie" },
      { id: "s3", name: "Grace O'Brien", role: "Kitchen porter" }],
    units: [{ id: "u1", name: "Walk-in fridge", type: "fridge" }, { id: "u2", name: "Prep fridge", type: "fridge" },
      { id: "u3", name: "Dessert fridge", type: "fridge" }, { id: "u4", name: "Freezer", type: "freezer" }],
    suppliers: [{ name: "West Coast Meats", products: "Beef, chicken, lamb", contact: "091 000 000" },
      { name: "Atlantic Fish Co.", products: "Fresh fish, shellfish", contact: "091 000 001" },
      { name: "Green Fields Produce", products: "Fruit and vegetables", contact: "091 000 002" },
      { name: "Lakeside Dairy", products: "Milk, cream, butter, cheese", contact: "091 000 003" }],
    menu: [{ id: "m1", name: "Seafood chowder", allergens: ["Fish", "Crustaceans", "Molluscs", "Milk", "Celery", "Gluten"] },
      { id: "m2", name: "Beef burger with brioche bun", allergens: ["Gluten", "Eggs", "Milk", "Sesame", "Mustard"] },
      { id: "m3", name: "Roast chicken, seasonal vegetables", allergens: ["Celery", "Sulphites"] },
      { id: "m4", name: "Fish and chips", allergens: ["Fish", "Gluten", "Eggs", "Mustard"] },
      { id: "m5", name: "Vegan curry with rice", allergens: ["Soya", "Mustard"] },
      { id: "m6", name: "Sticky toffee pudding", allergens: ["Gluten", "Eggs", "Milk", "Tree nuts"] }],
  });
  const records = [], staff = ["s1", "s2", "s3"], dishes = setup.menu.map(m => m.name);
  let n = 0;
  const add = (day, h, m, type, data, ok = true, msg = "", action = "") => {
    const at = new Date(day); at.setHours(h, m, Math.floor(rnd() * 59), 0);
    if (at > new Date()) return;
    records.push({ id: "demo" + (n++), type, at: at.toISOString(), date: isoDate(at), by: pick(staff), ok, msg, action, notes: "", voided: false, data });
  };
  for (let back = 30; back >= 0; back--) {
    const day = new Date(); day.setDate(day.getDate() - back); day.setHours(0, 0, 0, 0);
    add(day, 8, 5, "opening", { ...Object.fromEntries(setup.opening.map((_, i) => ["i" + i, "Yes"])), _items: setup.opening });
    for (const u of setup.units) for (const [h, m] of [[8, 15], [15, 30]]) {
      let t = u.type === "freezer" ? -(19 + Math.round(rnd() * 40) / 10) : Math.round((1.8 + rnd() * 2.4) * 10) / 10;
      if (u.id === "u3" && back === 12 && h === 15) { add(day, h, m, "temp", { unit: u.id, temp: 8.2 }, false, "Fridge must be ≤ 5 °C", "Moved food to another fridge – door seal torn, engineer booked"); continue; }
      add(day, h, m + Math.floor(rnd() * 20), "temp", { unit: u.id, temp: t });
    }
    if (back % 2 === 0) {
      const sup = pick(setup.suppliers);
      const chilled = sup.name !== "Green Fields Produce";
      add(day, 10, 20, "delivery", { supplier: sup.name, items: sup.products.split(",")[0], kind: chilled ? "Chilled" : "Ambient",
        temp: chilled ? Math.round((2 + rnd() * 2.5) * 10) / 10 : "", packaging: "Yes", dates: "Yes", accepted: "Yes" });
    }
    if (back === 18) add(day, 10, 40, "delivery", { supplier: "West Coast Meats", items: "Chicken breast 10 kg", kind: "Chilled", temp: 9.1, packaging: "Yes", dates: "Yes", accepted: "No" },
      false, "chilled must be ≤ 5 °C, delivery rejected", "Rejected and returned to supplier – driver informed, supplier emailed");
    for (let k = 0; k < 3; k++) add(day, 12 + k * 2, 10, "cook", { food: pick(dishes.slice(0, 5)), temp: Math.round((76 + rnd() * 12) * 10) / 10 });
    if (back === 6) add(day, 13, 50, "cook", { food: "Roast chicken, seasonal vegetables", temp: 68.5 }, false, "Core temperature must be ≥ 75 °C", "Continued cooking and re-probed – 79 °C after 10 min");
    if (back % 3 === 0) add(day, 16, 45, "cool", { food: "Seafood chowder", start: "14:30", startTemp: 85, end: "16:05", endTemp: 4.5 });
    add(day, 17, 0, "hothold", { food: pick(dishes.slice(0, 5)), temp: Math.round((64 + rnd() * 8) * 10) / 10 });
    add(day, 22, 30, "cleaning", { task: "c1", done: "Yes" });
    if (back % 7 === 1) add(day, 21, 0, "cleaning", { task: "c2", done: "Yes" });
    add(day, 23, 0, "closing", { ...Object.fromEntries(setup.closing.map((_, i) => ["i" + i, "Yes"])), _items: setup.closing });
  }
  const d0 = new Date(); d0.setDate(d0.getDate() - 20);
  add(d0, 9, 0, "probe", { probe: "Probe 1", ice: 0.3, boil: 99.6 });
  add(d0, 15, 0, "training", { trainee: "s3", topic: "Allergen awareness", trainer: "Online course" });
  add(d0, 16, 0, "cleaning", { task: "c3", done: "Yes" });
  const d1 = new Date(); d1.setDate(d1.getDate() - 9);
  add(d1, 11, 0, "pest", { kind: "Pest sighting", detail: "Droppings behind dry store shelving" }, false, "Issue reported", "Pest control company called – area cleaned, visit booked");
  return { setup, records };
}
