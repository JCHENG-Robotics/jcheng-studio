// The shared review bundle is mounted at shared.html and, through the LAN
// bridge, at the bare /review-workbench/ landing URL (the bridge serves
// shared.html without redirecting the browser).
export function isSharedMount(pathname: string): boolean {
  const trimmed = pathname.replace(/\/+$/, "");
  return pathname.endsWith("/shared.html") || trimmed === "/review-workbench";
}
