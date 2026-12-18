import { useCallback, useRef, useState } from "react";
import RepoSidebar from "./components/RepoSidebar.jsx";
import Chat from "./components/Chat.jsx";
import SourcePanel from "./components/SourcePanel.jsx";

export default function App() {
  const [repo, setRepo] = useState(null);
  const [openSource, setOpenSource] = useState(null);
  const repoIdRef = useRef(null);

  // The sidebar calls this both when you click a repo and when polling
  // refreshes its status, so only close the source panel if the repo changed.
  const handleSelect = useCallback((r) => {
    if ((r?.id ?? null) !== repoIdRef.current) setOpenSource(null);
    repoIdRef.current = r?.id ?? null;
    setRepo(r);
  }, []);

  return (
    <div className={`layout ${openSource ? "with-panel" : ""}`}>
      <RepoSidebar selectedId={repo?.id} onSelect={handleSelect} />
      <Chat key={repo?.id ?? "none"} repo={repo} onOpenSource={setOpenSource} />
      {openSource && <SourcePanel source={openSource} onClose={() => setOpenSource(null)} />}
    </div>
  );
}
