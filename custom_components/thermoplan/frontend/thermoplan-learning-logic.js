// Texts for the preheating results on the Learning tab. No DOM here (tests/frontend/learning-logic.test.mjs).

// "7 of 10 on time"
export function heatupSummary(list, T) {
  return T("ln_acc_summary").replace("{n}", list.filter((x) => x.result === "on_time").length).replace("{total}", list.length);
}

// By how much one preheating was off, and whether it had too little time in the first place.
export function heatupText(x, T) {
  const parts = [];
  if (x.result === "missed") parts.push(T("ln_acc_missing").replace("{n}", Math.max(0, x.target - x.t_end).toFixed(1)));
  else if (x.offset) parts.push(T(x.offset < 0 ? "ln_acc_before" : "ln_acc_after").replace("{n}", Math.abs(x.offset)));
  if (x.left != null) parts.push(T("ln_acc_left").replace("{n}", x.left));
  return parts.join(", ");
}
