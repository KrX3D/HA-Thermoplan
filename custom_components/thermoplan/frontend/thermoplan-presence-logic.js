// Pure logic for the presence rules (no DOM): how the states of a rule are named.

// Several persons count as one household (engine/household.py), so the labels say who is meant.
// Only the label changes, the stored value stays. `states`: [value, label] pairs; `T`: translation.
export function householdStates(states, personCount, T) {
  if (personCount < 2) return states;
  return states.map(([value, label]) => {
    if (value === "home") return [value, T("household_home")];
    if (value === "not_home") return [value, T("household_not_home")];
    return [value, `${T("household_everyone")}: ${label}`];
  });
}
