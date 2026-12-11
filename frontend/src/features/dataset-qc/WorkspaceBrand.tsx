import { Link } from "react-router-dom";
import { Icon } from "./Icons";

export function WorkspaceBrand({ homeTo, homeHref }: { homeTo?: string; homeHref?: string }) {
  const brand = (
    <>
      <span className="qc-brand-mark" aria-hidden="true"><Icon name="logo" size={22} /></span>
      <div><b>JCHENG</b><span>STUDIO</span></div>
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
