import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import axe from "axe-core";
import "../i18n";
import i18n from "../i18n";
import { EmergencyBanner } from "../components/EmergencyBanner";
import { StatusChip } from "../components/StatusChip";
import { LandingPage } from "../pages/LandingPage";
import { USED_TEXT_TOKEN_PAIRS, contrastRatio } from "../utils/contrast";

describe("Slate & Terracotta Design System and Accessibility", () => {
  it("meets WCAG 2.2 AA contrast ratios for all used text token pairs", () => {
    for (const pair of USED_TEXT_TOKEN_PAIRS) {
      const ratio = contrastRatio(pair.fg, pair.bg);
      expect(ratio, `${pair.name} contrast ratio ${ratio} < ${pair.minRatio}`).toBeGreaterThanOrEqual(pair.minRatio);
    }
  });

  it("renders all 6 token status chips with text labels and emergency priority badge", () => {
    render(
      <div>
        <StatusChip status="WAITING" />
        <StatusChip status="CALLED" />
        <StatusChip status="IN_CONSULTATION" />
        <StatusChip status="COMPLETED" />
        <StatusChip status="CANCELLED" />
        <StatusChip status="NO_SHOW" />
        <StatusChip status="WAITING" priorityLevel="EMERGENCY" showPriorityBadge />
      </div>
    );
    expect(screen.getAllByText("Waiting").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Called")).toBeInTheDocument();
    expect(screen.getByText("In Consultation")).toBeInTheDocument();
    expect(screen.getByText("Completed")).toBeInTheDocument();
    expect(screen.getByText("Cancelled")).toBeInTheDocument();
    expect(screen.getByText("No Show")).toBeInTheDocument();
    expect(screen.getByText("Priority")).toBeInTheDocument();
  });

  it("renders emergency 108/112 banner, switches to Tamil, and passes axe accessibility checks", async () => {
    const { container } = render(
      <MemoryRouter>
        <EmergencyBanner />
        <LandingPage />
      </MemoryRouter>
    );
    expect(screen.getByText(/108/)).toBeInTheDocument();
    expect(screen.getByText(/Find care near me/i)).toBeInTheDocument();

    const results = await axe.run(container);
    expect(results.violations).toEqual([]);

    await i18n.changeLanguage("ta");
    expect(document.documentElement.lang).toBe("ta");
    expect(screen.getByText(/108/)).toBeInTheDocument();
    await i18n.changeLanguage("en");
  });
});
