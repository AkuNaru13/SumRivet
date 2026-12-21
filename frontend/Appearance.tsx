import { ToggleGroup } from "./ToggleGroup";
import { Monitor, Moon, Sun } from "lucide-react";
import { useState } from "react";

const choices = { System: Monitor, Light: Sun, Dark: Moon };
const system = window.matchMedia("(prefers-color-scheme: light)");

function applyTheme() {
  const preference = sessionStorage.appearance;
  const light =
    preference === "Light" || (preference !== "Dark" && system.matches);
  document.documentElement.dataset.theme = light ? "light" : "dark";
  document
    .querySelector('meta[name="theme-color"]')
    ?.setAttribute("content", light ? "#f7f8fa" : "#0b1220");
}
system.addEventListener("change", applyTheme);
applyTheme();

export function Appearance() {
  const [active, select] = useState(sessionStorage.appearance || "System");
  return (
    <ToggleGroup
      label="Appearance"
      className="appearance"
      options={choices}
      value={active}
      suffix=" theme"
      onValueChange={(name) => {
        sessionStorage.appearance = name;
        select(name);
        applyTheme();
      }}
    />
  );
}
