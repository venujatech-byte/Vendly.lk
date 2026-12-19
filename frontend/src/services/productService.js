import { apiFileRequest, apiRequest } from "./apiClient";
import { cachedRequest, getReadCacheSession, invalidateReadCache } from "./readCache";

function minorUnitsToAmount(value = 0) {
  return value / 100;
}

// Convert the backend's safe storage fields into the existing inventory UI shape.
export function mapProductForInventory(product) {
  const variants = product.variantSummaries ?? [];
  const firstVariant = variants[0] ?? {};

  return {
    ...product,
    colour: product.colourName,
    category: product.categoryName || "Uncategorized",
    sku: firstVariant.sku ?? product.skuPrefix,
    barcode: firstVariant.barcode ?? "",
    costPrice: minorUnitsToAmount(product.costPriceMinor),
    sellingPrice: minorUnitsToAmount(product.sellingPriceMinor),
    compareAtPrice: minorUnitsToAmount(product.compareAtPriceMinor),
    weightKg: (product.weightGrams ?? 0) / 1000,
    lowStockThreshold: product.lowStockThreshold ?? 5,
    stock: product.availableStock ?? 0,
    approvedReviews: product.approvedReviewCount ?? 0,
    images: (product.media ?? [])
      .map((mediaItem) => mediaItem.url)
      .filter(Boolean),
    sizes: variants.length > 0
      ? variants.map((variant, index) => ({
          id: variant.id || variant.variantId || variant.sku || `${product.id}-${index}`,
          size: variant.size,
          sku: variant.sku ?? "",
          barcode: variant.barcode ?? "",
          stock: variant.stockAvailable ?? variant.stock ?? 0,
          stockOnHand: variant.stockOnHand ?? variant.stockAvailable ?? 0,
          stockReserved: variant.stockReserved ?? 0,
          stockAvailable: variant.stockAvailable ?? 0,
          costPrice: minorUnitsToAmount(variant.costPriceMinor ?? product.costPriceMinor),
          sellingPrice: minorUnitsToAmount(variant.sellingPriceMinor ?? product.sellingPriceMinor),
          sellingPriceMinor: variant.sellingPriceMinor ?? product.sellingPriceMinor,
          imageUrl: variant.imageUrl ?? "",
        }))
      : [
          {
            id: `${product.id}-default`,
            size: "",
            sku: product.skuPrefix || firstVariant.sku || "",
            barcode: firstVariant.barcode || "",
            stock: product.availableStock ?? 0,
            stockOnHand: product.availableStock ?? 0,
            stockReserved: 0,
            stockAvailable: product.availableStock ?? 0,
            costPrice: minorUnitsToAmount(product.costPriceMinor),
            sellingPrice: minorUnitsToAmount(product.sellingPriceMinor),
            sellingPriceMinor: product.sellingPriceMinor,
            imageUrl: (product.media ?? [])[0]?.url || "",
          },
        ],
  };
}

export async function getProducts(businessId, filters = {}) {
  // Read permission and the small revision marker are checked even when product data is cached.
  const session = getReadCacheSession();
  const { revision } = await apiRequest(`/businesses/${businessId}/inventory/version`);
  if (session !== getReadCacheSession()) throw new DOMException("The login session changed.", "AbortError");
  if (typeof revision !== "string" || !revision || revision.length > 128) {
    throw new Error("Inventory freshness could not be verified.");
  }
  const searchParameters = new URLSearchParams();

  if (filters.categoryId) {
    searchParameters.set("categoryId", filters.categoryId);
  }
  if (filters.status) {
    searchParameters.set("status", filters.status);
  }

  const query = searchParameters.toString();
  const prefix = `products:${businessId}:${encodeURIComponent(revision)}:`;
  // Remove obsolete revision data and pending loads while keeping other filters for the current revision.
  invalidateReadCache(`products:${businessId}:`, prefix);
  // Session memory remains reusable until a revision change, mutation or auth event invalidates it.
  return cachedRequest(`${prefix}${query}`, async () => {
    const products = new Map();
    const cursors = new Set();
    // Publish/cache the complete filtered list so sorting, totals and product selectors retain all rows.
    while (true) {
      const pageQuery = searchParameters.toString();
      const response = await apiRequest(
        `/businesses/${businessId}/products${pageQuery ? `?${pageQuery}` : ""}`,
      );
      for (const product of response.products) products.set(product.id, product);
      if (!response.hasMore) break;
      if (typeof response.nextCursor !== "string" || !response.nextCursor || cursors.has(response.nextCursor)) {
        throw new Error("Products could not be loaded. Reload the inventory list.");
      }
      cursors.add(response.nextCursor);
      searchParameters.set("after", response.nextCursor);
    }
    return [...products.values()].map(mapProductForInventory);
  }, Infinity);
}

export async function createProduct(businessId, productData) {
  const response = await apiRequest(`/businesses/${businessId}/products`, {
    method: "POST",
    body: productData,
  });
  invalidateReadCache(`products:${businessId}:`);

  return mapProductForInventory(response.product);
}

export async function generateProductDescription(businessId, productDetails) {
  const response = await apiRequest(
    `/businesses/${businessId}/products/generate-description`,
    {
      method: "POST",
      body: productDetails,
    },
  );
  // Generating draft text does not change stored inventory or invalidate its cache.
  return response.productInfo || {
    product_name: productDetails.name,
    brand: productDetails.brand || null,
    model: productDetails.model || null,
    category: productDetails.categoryName || "",
    description: response.description || "",
    highlights: [],
    specifications: [],
    missing_information: [],
    confidence: "low",
  };
}

export async function uploadProductMedia(businessId, productId, files) {
  const formData = new FormData();

  files.forEach((file) => formData.append("files", file));

  const response = await apiRequest(
    `/businesses/${businessId}/products/${productId}/media`,
    {
      method: "POST",
      body: formData,
    },
  );
  invalidateReadCache(`products:${businessId}:`);

  return mapProductForInventory(response.product);
}

export async function uploadVariantImage(businessId, productId, variantId, file) {
  const formData = new FormData();
  formData.append("file", file);
  const response = await apiRequest(
    `/businesses/${businessId}/products/${productId}/variants/${variantId}/image`,
    { method: "POST", body: formData },
  );
  // The new variant image is also part of cached inventory summaries.
  invalidateReadCache(`products:${businessId}:`);
  return mapProductForInventory(response.product);
}

export async function updateProduct(businessId, productId, changes) {
  const response = await apiRequest(
    `/businesses/${businessId}/products/${productId}`,
    {
      method: "PATCH",
      body: changes,
    },
  );

  // Clear every cached product filter only after the edit succeeds, including delegated status changes.
  invalidateReadCache(`products:${businessId}:`);
  return mapProductForInventory(response.product);
}

export async function removeProduct(businessId, productId) {
  const response = await apiRequest(`/businesses/${businessId}/products/${productId}`, {
    method: "DELETE",
  });
  invalidateReadCache(`products:${businessId}:`);
  return mapProductForInventory(response.product);
}

export async function updateProductStatus(businessId, productId, status) {
  return updateProduct(businessId, productId, { status });
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = decodeURIComponent(filename);
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export async function downloadInventoryWorkbook(businessId, productIds = []) {
  const searchParameters = new URLSearchParams();
  productIds.forEach((productId) => searchParameters.append("productId", productId));
  const query = searchParameters.toString();
  const file = await apiFileRequest(
    `/businesses/${businessId}/inventory-export.xlsx${query ? `?${query}` : ""}`,
  );
  downloadBlob(file.blob, file.filename);
}

export async function importInventoryWorkbook(businessId, file) {
  const formData = new FormData();
  formData.append("file", file);
  const response = await apiRequest(
    `/businesses/${businessId}/inventory-import`,
    { method: "POST", body: formData },
  );
  invalidateReadCache(`products:${businessId}:`);
  return response.import;
}

export async function adjustProductStock(
  businessId,
  productId,
  variantId,
  adjustment,
) {
  const response = await apiRequest(
    `/businesses/${businessId}/products/${productId}/variants/${variantId}/adjust-stock`,
    {
      method: "POST",
      body: adjustment,
    },
  );

  return mapProductForInventory(response.product);
}
