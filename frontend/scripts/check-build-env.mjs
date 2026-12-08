// Refuse to build the Studio with a secret-like VITE_* variable.
//
// Vite inlines every VITE_* value into the client bundle. These names are
// public build inputs, never a place for a gateway token, password or private
// key. This check runs as `prebuild`, before `vite build` writes dist/.
const SENSITIVE = /^VITE_.*(KEY|TOKEN|SECRET|PASSWORD|PRIVATE|CREDENTIAL).*$/i;

const offending = Object.keys(process.env).filter(
  (name) => SENSITIVE.test(name) && String(process.env[name] ?? "").trim() !== "",
);

if (offending.length > 0) {
  // Never print the value, only the variable name.
  console.error(
    "ERROR: refusing to build with secret-like VITE_* variables: " +
      offending.join(", ") +
      ". Build-time VITE_* values are public; keep the token on the backend.",
  );
  process.exit(1);
}

console.log("build-env OK: no secret-like VITE_* variables are set");
