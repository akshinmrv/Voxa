"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { HardDrive, Trash2 } from "lucide-react";
import { cleanStorage, getStorage } from "@/lib/api";
import type { CleanResult } from "@/lib/types";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";

const AGES = [7, 30, 90] as const;
const PARTS = ["dubs", "uploads", "voices", "history"] as const;

function useBytes() {
  const locale = useLocale();
  return (bytes: number) => {
    const gb = bytes / 1024 ** 3;
    const [value, unit] = gb >= 0.1 ? [gb, "GB"] : [bytes / 1024 ** 2, "MB"];
    return `${new Intl.NumberFormat(locale, { maximumFractionDigits: value < 10 ? 1 : 0 }).format(value)} ${unit}`;
  };
}

/**
 * What Voxa keeps on the disk, and removing the dubs that ended a while ago, with their
 * videos and work dirs (audit WP-04). It asks before it deletes, and says what will go.
 */
export function StorageCard() {
  const t = useTranslations("App.system.storage");
  const bytes = useBytes();
  const qc = useQueryClient();
  const [days, setDays] = useState<number>(30);
  const [plan, setPlan] = useState<CleanResult | null>(null);
  const query = useQuery({ queryKey: ["storage"], queryFn: getStorage, staleTime: 30_000 });
  const preview = useMutation({
    mutationFn: () => cleanStorage(days, true),
    onSuccess: setPlan,
  });
  const clean = useMutation({
    mutationFn: () => cleanStorage(days, false),
    onSuccess: () => {
      setPlan(null);
      void qc.invalidateQueries({ queryKey: ["storage"] });
      void qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
  const report = query.data;
  if (!report) return null;
  const nothing = plan !== null && plan.dubs === 0 && plan.folders === 0;

  return (
    <section aria-labelledby="system-storage" className="space-y-2">
      <h2 id="system-storage" className="text-ui-label uppercase text-muted-foreground">
        {t("title")}
      </h2>
      <div className="space-y-4 rounded-lg border border-border bg-surface-1 p-4">
        <div className="flex flex-wrap items-baseline gap-x-6 gap-y-2">
          <p className="flex items-center gap-2 text-ui-section">
            <HardDrive className="size-4 text-muted-foreground" aria-hidden />
            {t("total", { size: bytes(report.total) })}
          </p>
          <p className="text-ui-small text-muted-foreground">
            {t("free", { size: bytes(report.diskFree) })}
          </p>
        </div>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-ui-body sm:grid-cols-4">
          {PARTS.map((part) => (
            <div key={part}>
              <dt className="text-ui-small text-muted-foreground">{t(`parts.${part}`)}</dt>
              <dd className="font-medium">{bytes(report.parts[part])}</dd>
            </div>
          ))}
        </dl>
        <p className="break-all font-mono text-ui-mono text-fg-subtle">{report.folder}</p>
        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
          <label htmlFor="storage-age" className="text-ui-body text-muted-foreground">
            {t("olderThan")}
          </label>
          <Select
            id="storage-age"
            className="h-8 w-auto"
            value={String(days)}
            onChange={(e) => setDays(Number(e.target.value))}
          >
            {AGES.map((d) => (
              <option key={d} value={d}>
                {t("days", { count: d })}
              </option>
            ))}
          </Select>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => preview.mutate()}
            loading={preview.isPending}
          >
            {!preview.isPending && <Trash2 />} {t("clean")}
          </Button>
          {nothing && (
            <p className="text-ui-small text-muted-foreground" aria-live="polite">
              {t("nothing", { count: days })}
            </p>
          )}
          {(preview.isError || clean.isError) && (
            <p className="text-ui-small text-danger" aria-live="polite">
              {((preview.error ?? clean.error) as Error).message}
            </p>
          )}
        </div>
      </div>

      <AlertDialog
        open={plan !== null && !nothing}
        onOpenChange={(open) => !open && setPlan(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("confirmTitle")}</AlertDialogTitle>
            <AlertDialogDescription>
              {plan &&
                t("confirmBody", {
                  dubs: plan.dubs,
                  folders: plan.folders,
                  size: bytes(plan.bytes),
                  count: days,
                })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("keep")}</AlertDialogCancel>
            <AlertDialogAction destructive onClick={() => clean.mutate()}>
              {t("delete")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
