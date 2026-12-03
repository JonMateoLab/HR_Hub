"use client";

import { AskPage, type AskConfig } from "@/components/pages/AskPage";

const AT_ASK: AskConfig = {
  endpoint: "/api/attrition/ask",
  title: "Ask",
  subtitle:
    "Ask about attrition and headcount: voluntary, involuntary and total attrition over the last month, 3 months or 12 months, the headcount and its growth, by unit, level group or country. In English, Spanish or Portuguese. Every figure comes from the HC & Attrition file; the only estimates are the rates by level group, and they are marked.",
  suggestions: [
    { title: "How are we doing", items: ["How is attrition doing?", "What is the headcount and its growth?", "How many people left in the last 12 months?"] },
    { title: "Where it is highest", items: ["Which unit has the highest attrition?", "Which unit has the highest voluntary attrition?", "Attrition by level", "Which country has the highest attrition?"] },
    { title: "A unit or a level", items: ["What is the attrition of Digital Core?", "Voluntary attrition of Analysts", "Digital Core vs Cybersecurity"] },
    { title: "Other windows", items: ["Involuntary attrition in the last 3 months", "Attrition in the last month"] },
  ],
  sourceNote: "the HC & Attrition file",
  apiName: "The Attrition API (127.0.0.1:8100)",
  usesCut: false,
};

export function AtAskPage() {
  return <AskPage config={AT_ASK} />;
}
