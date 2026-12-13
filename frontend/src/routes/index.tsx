import { createFileRoute } from "@tanstack/react-router";
import { ChatMonitorDashboard } from "@/features/dashboard/components/ChatMonitorDashboard";
import { SITE } from "@/config/site";

export const Route = createFileRoute("/")({
  component: Index,
  head: () => ({
    meta: [
      { title: `Chat Monitor — ${SITE.clinicName}` },
      {
        name: "description",
        content:
          "Conversation intelligence dashboard for tracking lead conversion, customer journey, pain points, and at-risk follow-ups.",
      },
    ],
  }),
});

function Index() {
  return <ChatMonitorDashboard />;
}
