/** The HR areas of the hub. To publish a new area: add its routes under `app/<slug>/`, then flip `status` to "live" and set `href`.
 *  Nothing else needs to change: the hub, its counters and the "back to all areas" link read this list. */
export type ModuleStatus = "live" | "soon";
export type ModuleIcon = "chargeability" | "supply-demand" | "hc-plan" | "talent-acquisition" | "attrition" | "learning";

export interface HrModule {
  id: string;
  title: string;
  /** One line under the title. */
  tagline: string;
  description: string;
  status: ModuleStatus;
  /** Entry route (only meaningful when live). */
  href: string;
  icon: ModuleIcon;
  /** What the area will answer / does answer: short bullets. */
  highlights: string[];
  /** Replaces the «Live» label of a live area on its card (for example an area that is open but still being built). */
  badge?: string;
}

export const MODULES: HrModule[] = [
  {
    id: "chargeability",
    title: "Chargeability",
    tagline: "Utilisation of Iberia, reconciled to the official report",
    description: "Chargeability by service, country and level, a meeting walk-through (Focus), what a single photo does not say (Analysis) and a question box.",
    status: "live",
    href: "/chargeability",
    icon: "chargeability",
    highlights: ["Executive summary with filters", "Analysis: chronic or recent", "Ask in English, Spanish or Portuguese"],
  },
  {
    id: "supply-demand",
    title: "Supply & Demand",
    tagline: "Where the people are against where the work is",
    description: "Bench, upcoming roll-offs and open demand, to see gaps and surpluses before they hit chargeability.",
    status: "soon",
    href: "/supply-demand",
    icon: "supply-demand",
    highlights: ["Supply vs demand by skill", "Roll-offs and bench", "Coverage of open demand"],
  },
  {
    id: "hc-plan",
    title: "HC Plan",
    tagline: "Headcount plan against actuals",
    description: "The approved headcount plan by unit, with the actual evolution and the room left to hire.",
    status: "live",
    href: "/hc-plan",
    icon: "hc-plan",
    highlights: ["Plan vs actual by unit", "Hiring room", "Scenarios"],
  },
  {
    id: "talent-acquisition",
    title: "Talent Acquisition",
    tagline: "Demand and candidate pipeline of Iberia",
    description: "Managed demand (open, frozen, canceled and filled positions), ageing, the candidate pipeline, offers and joiners by source, and a question box.",
    status: "live",
    href: "/talent-acquisition",
    icon: "talent-acquisition",
    highlights: ["Open demand and ageing", "Pipeline by stage", "Ask in English, Spanish or Portuguese"],
  },
  {
    id: "attrition",
    title: "Attrition",
    tagline: "How many leave, and from where",
    description: "Voluntary and involuntary attrition and headcount growth by unit, level and country, to see where people are leaving before it hits delivery.",
    status: "live",
    href: "/attrition",
    icon: "attrition",
    highlights: ["Voluntary and involuntary attrition", "Rates by unit, level and country", "Drill down from Org Unit 2 to 5"],
  },
  {
    id: "learning",
    title: "Learning",
    tagline: "Training and skills of the people of Iberia",
    description: "Training hours, completion of mandatory courses and certifications, linked to the skills the demand asks for.",
    status: "soon",
    href: "/learning",
    icon: "learning",
    highlights: ["Training hours per person", "Mandatory courses and certifications", "Skills vs demand"],
  },
];

export const LIVE_COUNT = MODULES.filter((m) => m.status === "live").length;
