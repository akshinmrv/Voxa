import { useTranslations } from "next-intl";
import { Download } from "lucide-react";
import { DOWNLOAD_PATH, SITE } from "@/lib/site";
import { CopyCommand } from "./copy-command";
import { InstallSwitcher } from "./install-switcher";
import { Lines } from "./lines";

const INSTALL_DOC = `${SITE.repo}/blob/main/docs/INSTALL.md`;

export function Installation() {
  const t = useTranslations("Landing.install");
  const copy = { copyText: t("copy"), copiedText: t("copied"), copyLabel: t("copyLabel") };

  const tabs = [
    {
      id: "windows",
      label: t("tabs.windows"),
      panel: (
        <>
          <div className="lp-route__text">
            <h3>{t("tabs.windows")}</h3>
            <p>{t("windows.body")}</p>
            <p className="lp-meta">{t("windows.size")}</p>
            <p className="lp-meta">{t("windows.unsigned")}</p>
          </div>
          <div className="lp-route__do">
            <a className="lp-btn lp-btn--glass" href={DOWNLOAD_PATH}>
              <Download aria-hidden />
              {t("windows.button")}
            </a>
            <CopyCommand label={t("windows.shellLabel")} command={t("windows.shell")} {...copy} />
          </div>
        </>
      ),
    },
    {
      id: "unix",
      label: t("tabs.unix"),
      panel: (
        <>
          <div className="lp-route__text">
            <h3>{t("tabs.unix")}</h3>
            <p>{t("unix.body")}</p>
          </div>
          <div className="lp-route__do">
            <CopyCommand command={t("unix.command")} {...copy} />
            <CopyCommand label={t("unix.runLabel")} command={t("unix.run")} {...copy} />
          </div>
        </>
      ),
    },
    {
      id: "pipx",
      label: t("tabs.pipx"),
      panel: (
        <>
          <div className="lp-route__text">
            <h3>{t("tabs.pipx")}</h3>
            <p>{t("pipx.body")}</p>
          </div>
          <div className="lp-route__do">
            <CopyCommand command={t("pipx.command")} {...copy} />
            <CopyCommand label={t("pipx.runLabel")} command={t("pipx.run")} {...copy} />
          </div>
        </>
      ),
    },
    {
      id: "docker",
      label: t("tabs.docker"),
      panel: (
        <>
          <div className="lp-route__text">
            <h3>{t("tabs.docker")}</h3>
            <p>{t("docker.body")}</p>
          </div>
          <div className="lp-route__do">
            <CopyCommand command={t("docker.command")} {...copy} />
            <a className="lp-link" href={`${INSTALL_DOC}#docker`} target="_blank" rel="noopener noreferrer">
              {t("docker.more")}
            </a>
          </div>
        </>
      ),
    },
  ];

  return (
    <section id="install" className="lp-section" aria-labelledby="install-title">
      <div className="lp-container">
        <div className="lp-head">
          <h2 id="install-title" className="lp-gradient">
            <Lines text={t("title")} />
          </h2>
        </div>
        <InstallSwitcher tabs={tabs} label={t("title")} />
      </div>
    </section>
  );
}
