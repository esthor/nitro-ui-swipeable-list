import { defineConfig } from "@coderabbitai/config";

export default defineConfig({
  inheritance: false,
  tone_instructions:
    "Treat agents as capable collaborators: give context and desired outcomes, preserve autonomy, and flag concrete risks or boundary violations—not preferred process.",
  reviews: {
    profile: "assertive",
    request_changes_workflow: true,
    // Every pull request is reviewed, whichever branch it targets.
    auto_review: { enabled: true, drafts: true, auto_pause_after_reviewed_commits: 0, base_branches: [".*"] },
    high_level_summary_in_walkthrough: true,
    poem: false,
  },
  issue_enrichment: { planning: { auto_planning: { enabled: false } } },
});
