"use client";

import { AskPage, type AskConfig } from "@/components/pages/AskPage";

const HC_ASK: AskConfig = {
  endpoint: "/api/hcplan/ask",
  title: "Ask",
  subtitle:
    "Ask about the headcount plan: people, joiners, exits, promotions and attrition, by segment, country, unit or level. In English, Spanish or Portuguese. Every figure comes from the ATP export; nothing is estimated or made up.",
  suggestions: [
    { title: "How are we doing", items: ["How many people do we have and how will it change?", "How many joiners are planned by segment?"] },
    { title: "Where the change is", items: ["Which unit has the highest attrition rate?", "Why does the headcount of Digital Core change?", "Where are the involuntary exits by country?"] },
    { title: "Over time", items: ["How has headcount evolved by month?"] },
  ],
  sourceNote: "the ATP export",
  apiName: "The HC Plan API (127.0.0.1:8100)",
  usesCut: false,
};

export function HcAskPage() {
  return <AskPage config={HC_ASK} />;
}
