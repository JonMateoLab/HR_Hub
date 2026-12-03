"use client";

import { AskPage, type AskConfig } from "@/components/pages/AskPage";

const TA_ASK: AskConfig = {
  endpoint: "/api/talent/ask",
  title: "Ask",
  subtitle:
    "Ask about demand and candidates: open, frozen, canceled and filled positions, the pipeline, offers and joiners, by unit, skill, level, city, source or month. In English, Spanish or Portuguese. Every figure comes from the monthly Recruiting file; nothing is estimated or made up.",
  suggestions: [
    { title: "How are we doing", items: ["How are we doing?", "How many positions are open?", "How many open positions are overdue?"] },
    { title: "Where the demand is", items: ["Which unit has the most open positions?", "Open positions by skill", "Which skill has the lowest share filled?", "How old are the open requisitions?"] },
    { title: "Candidates and joiners", items: ["How many joiners do we have and where do they come from?", "Why are offers rejected?", "Candidates by Org Unit L3", "When will the filled positions start?"] },
    { title: "By country and over time", items: ["How many open positions in Spain?", "How many open positions in Portugal?", "How has it evolved month by month?"] },
  ],
  sourceNote: "the monthly Recruiting file",
  apiName: "The Talent Acquisition API (127.0.0.1:8100)",
  usesCut: false,
};

export function TaAskPage() {
  return <AskPage config={TA_ASK} />;
}
