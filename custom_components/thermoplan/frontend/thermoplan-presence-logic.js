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

// One line per presence rule that switches to the profile, worded like the rows on the Settings tab.
export function rulesOfProfile(settings, profile, T) {
  const label = (value) => {
    const plain = value === "home" ? T("state_home") : value === "not_home" ? T("state_not_home") : value;
    return householdStates([[value, plain]], settings.person_entities.length, T)[0][1];
  };
  return settings.presence_rules.filter((rule) => rule.profile === profile).map((rule) =>
    `${T("rule_from")} "${rule.from_state ? label(rule.from_state) : T("rule_any")}" ${T("rule_to")} "${label(rule.state)}"`
    + (rule.delay ? ` ${T("rule_after_minutes").replace("{n}", rule.delay)}` : ""));
}

// Question before a profile is removed; names the presence rules that go with it.
export function removeProfileQuestion(settings, profile, T) {
  const rules = rulesOfProfile(settings, profile, T);
  const question = T("confirm_remove").replace("{profile}", () => profile);
  return rules.length ? `${question}\n\n${T("confirm_remove_rules")}\n${rules.map((r) => `• ${r}`).join("\n")}` : question;
}
