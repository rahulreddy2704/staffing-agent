import { expect, test } from "@playwright/test";

import { choice, classify, isResumeInput, prefersResume, valueFor } from "../src/lib/fields";
import { isAllowedPortal, safeLink } from "../src/lib/portal";
import type { PreparedSubmission } from "../src/lib/types";

(globalThis as { __PORTAL_ORIGINS__?: string[] }).__PORTAL_ORIGINS__ = ["http://localhost:3000", "https://app.staffpilot.example"];

const RAVI: PreparedSubmission = {
  id: "s1",
  status: "ready",
  method: "portal",
  posting_url: "https://www.dice.com/job-detail/1",
  matches_page: true,
  job: { id: "j1", title: "Java Developer" },
  end_client: "Bank of X",
  candidate: {
    id: "c1",
    full_name: "Ravi Kumar",
    first_name: "Ravi",
    last_name: "Kumar",
    email: "ravi@example.com",
    phone: "+12145550100",
    city: "Dallas",
    state: "TX",
    country: "US",
    linkedin_url: "https://www.linkedin.com/in/ravi",
    title: "Java Developer",
    years_experience: "8.5",
    work_authorization: "H1B",
    requires_sponsorship: true,
    availability: "Immediately",
  },
  rate: { amount: "65.00", unit: "hour" },
  resume: { filename: "Ravi.pdf", content_type: "application/pdf", kind: "base" },
};

test("fields are recognized from their labels, names and autocomplete", () => {
  const cases: [string, string | undefined, string | null][] = [
    ["First Name *", undefined, "first_name"],
    ["job_application[last_name]", undefined, "last_name"],
    ["Email address", undefined, "email"],
    ["Phone number", undefined, "phone"],
    ["LinkedIn Profile URL", undefined, "linkedin"],
    ["Will you now or in the future require sponsorship?", undefined, "sponsorship"],
    ["Are you legally authorized to work in the United States?", undefined, "work_auth"],
    ["Years of experience", undefined, "years"],
    ["Desired hourly rate", undefined, "rate"],
    ["When can you start?", undefined, "availability"],
    ["Current job title", undefined, "title"],
    ["", "given-name", "first_name"],
    ["", "section-contact tel", "phone"],
    // Someone else's details are never the consultant's.
    ["Current company name", undefined, null],
    ["Reference email", undefined, null],
    ["Accurate information", undefined, null],
    ["Your rating of this site", undefined, null],
    ["How did you hear about us?", undefined, null],
  ];
  for (const [text, autocomplete, kind] of cases) {
    expect(classify({ text, autocomplete }), text || autocomplete).toBe(kind);
  }
});

test("values come from the prepared consultant, nothing invented", () => {
  expect(valueFor("location", RAVI)).toBe("Dallas, TX");
  expect(valueFor("years", RAVI)).toBe("8");
  expect(valueFor("rate", RAVI)).toBe("$65/hr");
  expect(valueFor("rate", RAVI, true)).toBe("65");
  expect(valueFor("sponsorship", RAVI)).toBe("Yes");
  const unknown = { ...RAVI, candidate: { ...RAVI.candidate, requires_sponsorship: null, availability: null } };
  expect(valueFor("sponsorship", unknown)).toBeNull();
  expect(valueFor("availability", unknown)).toBeNull();
  expect(valueFor("rate", { ...RAVI, rate: null })).toBeNull();
});

test("yes/no questions pick the right choice", () => {
  expect(choice("sponsorship", RAVI, ["Select…", "Yes", "No"])).toBe(1);
  const citizen = { ...RAVI, candidate: { ...RAVI.candidate, requires_sponsorship: false, work_authorization: "US Citizen" } };
  expect(choice("sponsorship", citizen, ["Yes", "No"])).toBe(1);
  expect(choice("work_auth", citizen, ["Yes, I am authorized", "No"])).toBe(0);
  expect(choice("work_auth", RAVI, ["US Citizen", "Green Card", "H1B", "Other"])).toBe(2);
  expect(choice("state", RAVI, ["CA", "NY", "TX"])).toBe(2);
  const noVisa = { ...RAVI, candidate: { ...RAVI.candidate, work_authorization: null } };
  expect(choice("work_auth", noVisa, ["Yes", "No"])).toBeNull();
});

test("the resume goes to a resume input, not a cover letter or photo", () => {
  expect(isResumeInput("Cover Letter")).toBe(false);
  expect(isResumeInput("Profile photo")).toBe(false);
  expect(isResumeInput("Attach")).toBe(true);
  expect(prefersResume("Resume/CV")).toBe(true);
});

test("only configured portals and http(s) links", () => {
  expect(isAllowedPortal("http://localhost:3000")).toBe(true);
  expect(isAllowedPortal("http://localhost:4000")).toBe(false);
  expect(isAllowedPortal("https://app.staffpilot.example")).toBe(true);
  expect(isAllowedPortal("https://evil.example")).toBe(false);
  expect(isAllowedPortal("https://app.staffpilot.example/path")).toBe(false);
  expect(safeLink("javascript:alert(1)")).toBeNull();
  expect(safeLink("https://www.dice.com/job-detail/1")).toBe("https://www.dice.com/job-detail/1");
});
