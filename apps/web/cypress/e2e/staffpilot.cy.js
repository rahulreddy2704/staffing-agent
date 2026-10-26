/* global cy, Cypress, describe, it */

function owner() {
  const id = `${Date.now()}-${Cypress._.random(100000, 999999)}`;
  return {
    agency_name: `Cypress Staffing ${id}`,
    name: "Cypress Owner",
    email: `cypress-${id}@example.com`,
    password: `Cypress-pass-${id}`,
  };
}

function createAgency(account) {
  cy.request("POST", "/api/v1/auth/signup", account).its("status").should("eq", 201);
}

function sidebar() {
  return cy.get('aside[aria-label="Sidebar"]');
}

describe("StaffPilot real browser workflows", () => {
  it("redirects a signed-out visitor to login and preserves the destination", () => {
    cy.visit("/dashboard");
    cy.location("pathname").should("eq", "/login");
    cy.location("search").should("eq", "?next=%2Fdashboard");
    cy.contains("h1", "Sign in").should("be.visible");
  });

  it("signs up, shows agency activity, signs out and logs back in", () => {
    const account = owner();
    cy.visit("/signup");
    cy.get('input[name="agency_name"]').type(account.agency_name);
    cy.get('input[name="name"]').type(account.name);
    cy.get('input[name="email"]').type(account.email);
    cy.get('input[name="password"]').type(account.password, { log: false });
    cy.intercept("POST", "/api/v1/auth/signup").as("signup");
    cy.contains("button", "Create workspace").click();
    cy.wait("@signup").its("response.statusCode").should("eq", 201);
    cy.location("pathname", { timeout: 30000 }).should("eq", "/onboarding");
    sidebar().contains("a", /^Dashboard$/).click();
    cy.location("pathname").should("eq", "/dashboard");
    cy.contains("h1", /^Welcome, Cypress/).should("be.visible");
    sidebar().should("contain.text", account.agency_name);
    cy.get('section[aria-labelledby="recent-activity-title"]').should("contain.text", "Created the agency");

    sidebar().contains("button", "Account menu:").click();
    cy.contains('[role="menuitem"]', "Sign out").click();
    cy.location("pathname").should("eq", "/login");
    cy.visit("/dashboard");
    cy.location("pathname").should("eq", "/login");
    cy.get('input[name="email"]').type(account.email);
    cy.get('input[name="password"]').type(account.password, { log: false });
    cy.contains("button", /^Sign in$/).click();
    cy.location("pathname").should("eq", "/dashboard");
    cy.contains("h1", /^Welcome, Cypress/).should("be.visible");
  });

  it("rejects invalid credentials without granting access", () => {
    const account = owner();
    createAgency(account);
    cy.clearCookies();
    cy.visit("/login");
    cy.get('input[name="email"]').type(account.email);
    cy.get('input[name="password"]').type(`${account.password}-wrong`, { log: false });
    cy.intercept("POST", "/api/v1/auth/login").as("login");
    cy.contains("button", /^Sign in$/).click();
    cy.wait("@login").its("response.statusCode").should("eq", 401);
    cy.contains("Invalid email or password.").should("be.visible");
    cy.visit("/dashboard");
    cy.location("pathname").should("eq", "/login");
  });

  it("keeps Recruitment off until the owner enables it", () => {
    createAgency(owner());
    cy.visit("/dashboard");
    sidebar().contains("a", /^Jobs$/).should("not.exist");
    sidebar().contains("a", /^Bench$/).should("be.visible");
    cy.visit("/jobs");
    cy.contains("h2", "Recruitment is turned off").should("be.visible");
    cy.visit("/settings/team");
    cy.get('section[aria-labelledby="recruitment_enabled-title"]').within(() => {
      cy.contains("button", "Turn on Recruitment").click();
      cy.contains("Recruitment is on").should("be.visible");
    });
    sidebar().contains("a", /^Jobs$/).should("be.visible");
    cy.visit("/jobs");
    cy.contains("h1", /^Jobs$/).should("be.visible");
  });

  it("imports a synthetic consultant and adds them to the bench", () => {
    createAgency(owner());
    const csv = 'First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills\nRavi,Kumar,ravi@example.com,(214) 555-0121,Java Developer,Dallas,TX,"Java, Spring Boot"';
    cy.visit("/candidates/import");
    cy.contains('[role="tab"]', "Import a CSV").click();
    cy.get('input[type="file"][accept*="csv"]').selectFile({
      contents: Cypress.Buffer.from(csv),
      fileName: "cypress-bench.csv",
      mimeType: "text/csv",
    });
    cy.contains("button", "Continue to column mapping").click();
    cy.contains("button", /^Import 1 row$/).click();
    cy.contains("h1, h2", "Import finished").should("be.visible");
    cy.visit("/bench");
    cy.contains("button", "Add consultants").click();
    cy.get('[role="dialog"]').within(() => {
      cy.contains("label", "Ravi Kumar").find('input[type="checkbox"]').check();
      cy.contains("button", "Add 1 to the bench").click();
    });
    cy.get('[role="dialog"]').should("not.exist");
    cy.get('table[aria-label="Bench"]').within(() => {
      cy.contains("a", "Ravi Kumar").should("be.visible");
      cy.contains("On bench").should("be.visible");
    });
    cy.reload();
    cy.get('table[aria-label="Bench"]').contains("a", "Ravi Kumar").should("be.visible");
  });
});
