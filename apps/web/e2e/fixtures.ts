import fs from "node:fs";
import path from "node:path";
import { type APIRequestContext, test as base, expect } from "@playwright/test";

export const API_URL = `http://localhost:${process.env.E2E_API_PORT ?? 8100}`;
export const PDF_FIXTURE = path.join(__dirname, ".artifacts", "synthetic-paper.pdf");

/**
 * The synthetic paper with a unique trailing PDF comment. The backend de-duplicates uploads by
 * SHA-256, so each test gets its own distinct (but identical-content) paper.
 */
export function uniquePdf(tag: string): Buffer {
  return Buffer.concat([fs.readFileSync(PDF_FIXTURE), Buffer.from(`\n% e2e ${tag}\n`)]);
}

type Collection = { id: string; name: string };
type Document = { id: string; title: string; status: string; chunk_count: number };

/** Thin client for seeding the isolated E2E backend directly through its public API. */
export class Seed {
  constructor(private readonly request: APIRequestContext) {}

  async collection(name: string): Promise<Collection> {
    const r = await this.request.post(`${API_URL}/api/v1/collections`, { data: { name } });
    expect(r.status(), await r.text()).toBe(201);
    return r.json();
  }

  async uploadPaper(collectionId: string, title: string): Promise<Document> {
    const r = await this.request.post(`${API_URL}/api/v1/documents/upload`, {
      multipart: {
        file: { name: `${title}.pdf`, mimeType: "application/pdf", buffer: uniquePdf(title) },
        collection_id: collectionId,
        title,
      },
    });
    expect(r.status(), await r.text()).toBe(202);
    return this.waitReady((await r.json()).id);
  }

  /** Polls until the background worker has processed the document. */
  async waitReady(documentId: string): Promise<Document> {
    let doc: Document | undefined;
    await expect
      .poll(
        async () => {
          doc = await (await this.request.get(`${API_URL}/api/v1/documents/${documentId}`)).json();
          return doc?.status;
        },
        { timeout: 30_000, message: "document was not processed by the worker" },
      )
      .toBe("ready");
    return doc!;
  }

  async collectionWithPaper(name: string): Promise<{ collection: Collection; document: Document }> {
    const collection = await this.collection(name);
    const document = await this.uploadPaper(collection.id, `${name} paper`);
    return { collection, document };
  }
}

/** Fails a test on uncaught page errors or console errors (React/Next runtime problems). */
export const test = base.extend<{
  seed: Seed;
  /** Declare HTTP error statuses a test provokes on purpose (the browser logs them as console errors). */
  allowHttpErrors: (...statuses: number[]) => void;
  consoleErrors: string[];
}>({
  seed: async ({ request }, use) => use(new Seed(request)),
  allowHttpErrors: async ({}, use, testInfo) => {
    const allowed = new Set<number>();
    (testInfo as unknown as { _allowedStatuses: Set<number> })._allowedStatuses = allowed;
    await use((...statuses) => statuses.forEach((s) => allowed.add(s)));
  },
  consoleErrors: [
    async ({ page }, use, testInfo) => {
      const errors: string[] = [];
      page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
      page.on("console", (m) => {
        if (m.type() !== "error") return;
        const status = /status of (\d{3})/.exec(m.text())?.[1];
        const allowed = (testInfo as unknown as { _allowedStatuses?: Set<number> })._allowedStatuses;
        if (status && allowed?.has(Number(status))) return;
        errors.push(`console: ${m.text()}`);
      });
      await use(errors);
      expect(errors, "browser errors during the test").toEqual([]);
    },
    { auto: true },
  ],
});

export const unique = (prefix: string) => `${prefix} ${Date.now().toString(36)}`;

export { expect };
