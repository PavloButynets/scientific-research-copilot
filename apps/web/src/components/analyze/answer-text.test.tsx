import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AnswerModeBadge } from "@/components/shared/status-badges";
import { AnswerText } from "./answer-text";

function renderAnswer(content: string, markers = [1, 2], active: number | null = null) {
  const onMarker = vi.fn();
  const view = render(<AnswerText content={content} markers={markers} active={active} onMarker={onMarker} />);
  return { onMarker, ...view };
}

describe("AnswerText", () => {
  it("turns known [n] markers into clickable citation chips", async () => {
    const { onMarker } = renderAnswer("Budgets are enforced [1]. Pools are shared [1, 2].");
    const chips = screen.getAllByRole("button", { name: /Show citation/ });
    expect(chips.map((c) => c.textContent)).toEqual(["1", "1", "2"]);
    await userEvent.click(screen.getAllByRole("button", { name: "Show citation 2" })[0]);
    expect(onMarker).toHaveBeenCalledWith(2);
  });

  it("renders markers without a matching source as inert, flagged chips", () => {
    renderAnswer("Unsupported claim [7].");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByTitle("No matching citation")).toHaveTextContent("7");
  });

  it("highlights the active citation", () => {
    renderAnswer("A [1]. B [2].", [1, 2], 2);
    expect(screen.getByRole("button", { name: "Show citation 2" }).className).toContain("bg-primary");
    expect(screen.getByRole("button", { name: "Show citation 1" }).className).not.toContain("bg-primary text-primary-foreground");
  });

  it("renders paragraphs, bullet and numbered lists, headings, bold and code", () => {
    const { container } = renderAnswer(
      "## Findings\n\n- first [1]\n- second\n\n1. one\n2. two\n\nUse **bold** and `code` here.",
    );
    expect(container.querySelectorAll("ul > li")).toHaveLength(2);
    expect(container.querySelectorAll("ol > li")).toHaveLength(2);
    expect(screen.getByText("Findings").tagName).toBe("P");
    expect(screen.getByText("bold").tagName).toBe("STRONG");
    expect(screen.getByText("code").tagName).toBe("CODE");
  });

  it("never interprets model output as HTML", () => {
    const { container } = renderAnswer('<img src=x onerror="alert(1)"> [1]');
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain('<img src=x onerror="alert(1)">');
  });

  it("does not italicize stray asterisks from PDF text", () => {
    const { container } = renderAnswer("p < 0.05 * significant * result");
    expect(container.querySelector("em")).toBeNull();
  });
});

describe("AnswerModeBadge", () => {
  it.each([
    ["generated", "AI-generated"],
    ["extractive", "Extractive — not AI-generated"],
    ["insufficient_evidence", "Insufficient evidence"],
    [null, "unknown"],
  ])("labels %s answers", (mode, label) => {
    render(<AnswerModeBadge mode={mode} />);
    expect(screen.getByText(label, { exact: false })).toBeInTheDocument();
  });
});
