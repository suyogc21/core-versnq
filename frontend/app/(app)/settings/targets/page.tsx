"use client";

import { PageHeader } from "@/components/app/app-shell";
import { TargetsTable } from "@/components/crm/targets";

export default function TargetsSettingsPage() {
  return (
    <>
      <PageHeader back={{ href: "/settings", label: "Settings" }} title="Targets" />
      <div className="mx-auto w-full max-w-5xl p-4 sm:p-8">
        <TargetsTable />
      </div>
    </>
  );
}
