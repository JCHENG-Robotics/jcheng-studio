import { Link } from "react-router-dom";


export function WorkspaceBrand({ homeTo, homeHref }: { homeTo?: string; homeHref?: string }) {
  const brand = (
    <>
      <img src="/jcheng.png" alt="" width="38" height="38" style={{ borderRadius: 8 }} />
      <div><b>Jcheng</b><span>工作台</span></div>
    </>
  );

  if (homeHref) {
    return <a href={homeHref} className="qc-brand" aria-label="返回 Studio 首页">{brand}</a>;
  }
  return homeTo ? (
    <Link to={homeTo} className="qc-brand" aria-label="返回 Studio 首页">
      {brand}
    </Link>
  ) : (
    <div className="qc-brand">{brand}</div>
  );
}
