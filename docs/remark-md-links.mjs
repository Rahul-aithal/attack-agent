// Pages link to each other with relative `.md` paths so links also work when read on GitHub.
// This turns them into site URLs at build time.
import path from "node:path";

export function remarkMdLinks({ contentDir, base }) {
  return (tree, file) => {
    const visit = (node) => {
      if ((node.type === "link" || node.type === "definition") && !/^([a-z]+:|\/|#)/i.test(node.url)) {
        const [target, hash] = node.url.split("#");
        if (target.endsWith(".md")) {
          const slug = path
            .relative(contentDir, path.resolve(path.dirname(file.path), target))
            .replaceAll(path.sep, "/")
            .replace(/\.md$/, "")
            .replace(/(^|\/)index$/, "");
          node.url = `${base}/${slug ? `${slug}/` : ""}${hash ? `#${hash}` : ""}`;
        }
      }
      node.children?.forEach(visit);
    };
    visit(tree);
  };
}
