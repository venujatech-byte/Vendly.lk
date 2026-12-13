import { Reveal, ScrollReveal } from "./Motion";
// React tools manage repeated table rows and interactive component state.
import { Fragment, useState } from "react";
import {
  CheckSquare,
  ChevronDown,
  ChevronRight,
  Download,
  ExternalLink,
  Link,
  Package,
  PackagePlus,
  Pencil,
  Star,
  Trash2,
  X,
} from "lucide-react";
import ActionMenu from "./ActionMenu";
import TablePagination from "./TablePagination";
import SortableHeader from "./SortableHeader";
import CustomSelect from "./CustomSelect";
import useTablePagination from "../hooks/useTablePagination";
import useTableSort from "../hooks/useTableSort";

// Product data, stock calculation helpers, and the nested size table.
import {
  getProductStock,
  getProductStockStatus,
} from "../utils/inventory";
import ProductSizesTable from "./ProductVariantsTable";

import "./OrderTable.css";
import "./InventoryTable.css";

// Convert a number into Sri Lankan Rupee text for table prices.
function formatCurrency(amount) {
  return `LKR ${amount.toLocaleString("en-LK", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

// Convert "in-stock" style values into readable labels such as "In Stock".
function formatStatus(status) {
  return status
    .split("-")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

const inventorySortAccessors = {
  product: (product) => product.name,
  sku: (product) => product.hasSizes ? "Multiple SKUs" : product.sku,
  category: (product) => product.category || "Uncategorized",
  price: (product) => product.sellingPrice ?? 0,
  weight: (product) => product.weightKg ?? 0,
  stock: (product) => getProductStock(product),
  status: (product) => getProductStockStatus(product),
};

// Show a product photo and fall back to a package icon if the image fails.
function ProductImage({ product, imageNumber = 0 }) {
  // Each photo component remembers whether its own image failed to load.
  const [imageFailed, setImageFailed] = useState(false);
  const imageSource = product.images?.[imageNumber];

  return (
    <span
      className="inventory-table__product-image"
      style={product.colourHex ? { color: product.colourHex } : undefined}
    >
      {imageSource && !imageFailed ? (
        <img
          src={imageSource}
          alt={product.name}
          onError={() => setImageFailed(true)}
        />
      ) : (
        <Package size={21} aria-hidden="true" />
      )}
    </span>
  );
}

function DescriptionPreview({ description }) {
  const [isExpanded, setIsExpanded] = useState(false);
  const text = String(description || "").trim();
  const previewLength = 240;
  const hasMore = text.length > previewLength;
  const visibleText = !hasMore || isExpanded
    ? text
    : `${text.slice(0, previewLength).trimEnd()}…`;

  return (
    <>
      <p>{visibleText || "No description added."}</p>
      {hasMore && (
        <button
          type="button"
          className="inventory-table__description-toggle"
          aria-expanded={isExpanded}
          onClick={() => setIsExpanded((current) => !current)}
        >
          {isExpanded ? "Show less" : "View full description"}
        </button>
      )}
    </>
  );
}

// Expanded content used only by products that have size variants.
function SizeStockDetails({ product, onViewReviews, onAdjustStock, onEditProduct, onRemoveProduct }) {
  return (
    <Reveal className="inventory-table__size-details">
      {/* Size summary and seller actions. */}
      <header className="inventory-table__size-header">
        <div>
          <h3>Sizes &amp; Stock</h3>
          <span>
            {product.sizes.length} sizes • {getProductStock(product)} total units
          </span>
        </div>

        <div className="inventory-table__size-actions">
          <button type="button" onClick={() => onAdjustStock?.(product)}>
            <PackagePlus size={16} aria-hidden="true" />
            Adjust Stock
          </button>
          <button type="button" onClick={() => onEditProduct?.(product)}>
            <Pencil size={16} aria-hidden="true" />
            Edit Product
          </button>
          <button type="button" className="inventory-table__danger-button" onClick={() => onRemoveProduct?.(product)}>
            <Trash2 size={16} aria-hidden="true" />
            Remove Product
          </button>
          <button type="button" onClick={() => onViewReviews?.(product)}>
            <Star size={16} aria-hidden="true" />
            View Reviews
          </button>
        </div>
      </header>

      {/* Shared description and photos for every size of this product. */}
      <div className="inventory-table__size-overview">
        <section>
          <h4>Product Description</h4>
          <DescriptionPreview description={product.description} />
        </section>

        <section>
          <h4>Product Photos</h4>
          <div className="inventory-table__images">
            {(product.images ?? []).map((image, index) => (
              <ProductImage
                key={image}
                product={product}
                imageNumber={index}
              />
            ))}
          </div>
        </section>

        <section>
          <h4>Warranty</h4>
          <p>
            {product.warrantyPeriodMonths
              ? `${product.warrantyPeriodMonths} month${product.warrantyPeriodMonths === 1 ? "" : "s"} warranty for future sales.`
              : "No warranty is currently offered."}
          </p>
        </section>
      </div>

      {/* Size-level SKU, barcode, stock, and status rows. */}
      <ProductSizesTable
        sizes={product.sizes}
        onAdjustStock={(variantId) => onAdjustStock?.(product, variantId)}
      />
    </Reveal>
  );
}

// Expanded content for a simple product that does not have sizes.
function SimpleProductDetails({ product, onViewReviews, onAdjustStock, onEditProduct, onRemoveProduct }) {
  return (
    <Reveal className="inventory-table__details">
      {/* Product description and photo gallery. */}
      <section className="inventory-table__description">
        <h3>Product Description</h3>
        <DescriptionPreview description={product.description} />

        <h3>Product Images</h3>
        <div className="inventory-table__images">
          {(product.images ?? []).map((image, index) => (
            <ProductImage
              key={image}
              product={product}
              imageNumber={index}
            />
          ))}
        </div>
      </section>

      {/* Pricing, barcode, and weight information. */}
      <section className="inventory-table__information">
        <div>
          <span>Barcode</span>
          <strong>{product.barcode}</strong>
        </div>
        <div>
          <span>Cost Price</span>
          <strong>{formatCurrency(product.costPrice)}</strong>
        </div>
        <div>
          <span>Selling Price</span>
          <strong>{formatCurrency(product.sellingPrice)}</strong>
        </div>
        <div>
          <span>Weight</span>
          <strong>{product.weightKg.toFixed(2)} kg</strong>
        </div>
        <div>
          <span>Warranty</span>
          <strong>{product.warrantyPeriodMonths ? `${product.warrantyPeriodMonths} month${product.warrantyPeriodMonths === 1 ? "" : "s"}` : "No warranty"}</strong>
        </div>
      </section>

      {/* Current stock and approved review count. */}
      <section className="inventory-table__information">
        <div>
          <span>Available Stock</span>
          <strong>{getProductStock(product)}</strong>
        </div>
        <div>
          <span>Approved Reviews</span>
          <strong>
            {product.approvedReviews}
            <Star
              className="inventory-table__star"
              size={15}
              fill="currentColor"
              aria-hidden="true"
            />
          </strong>
        </div>
      </section>

      {/* Actions available to the seller for this product. */}
      <section className="inventory-table__actions">
        <button type="button" onClick={() => onEditProduct?.(product)}>
          <Pencil size={17} aria-hidden="true" />
          Edit Product
        </button>
        <button type="button" className="inventory-table__danger-button" onClick={() => onRemoveProduct?.(product)}>
          <Trash2 size={17} aria-hidden="true" />
          Remove Product
        </button>
        <button type="button" onClick={() => onAdjustStock?.(product)}>
          <PackagePlus size={17} aria-hidden="true" />
          Adjust Stock
        </button>
        <button type="button" onClick={() => onViewReviews?.(product)}>
          <Star size={17} aria-hidden="true" />
          View Reviews
        </button>
      </section>
    </Reveal>
  );
}

function InventoryTable({
  products = [],
  filterControls,
  categories = [],
  onViewReviews,
  onAdjustStock,
  onEditProduct,
  onRemoveProduct,
  onOpenProductChat,
  onCopyProductChatLink,
  onChangeStatus,
  onChangeCategory,
  onExportSelected,
}) {
  // Track the one expanded row and all checkbox-selected products.
  const [expandedProductId, setExpandedProductId] = useState(
    null,
  );
  const [selectedProductIds, setSelectedProductIds] = useState([]);
  const sorting = useTableSort(products, inventorySortAccessors);
  const pagination = useTablePagination(sorting.sortedItems);

  // True when every visible product checkbox is selected.
  const allProductsSelected =
    products.length > 0 && selectedProductIds.length === products.length;

  // Open the clicked product, or close it if it is already open.
  function toggleExpandedProduct(productId) {
    setExpandedProductId((currentProductId) =>
      currentProductId === productId ? null : productId,
    );
  }

  // Add or remove one product ID from the selected ID array.
  function toggleSelectedProduct(productId) {
    setSelectedProductIds((currentIds) => {
      if (currentIds.includes(productId)) {
        return currentIds.filter((id) => id !== productId);
      }

      return [...currentIds, productId];
    });
  }

  // Select every product or clear the complete selection.
  function toggleAllProducts() {
    if (allProductsSelected) {
      setSelectedProductIds([]);
      return;
    }

    setSelectedProductIds(products.map((product) => product.id));
  }

  return (
    <ScrollReveal as="section" position={4}
      className="orders-table-section inventory-table-section"
      aria-label="Inventory products"
    >
      {filterControls && (
        <div className="orders-table__filters-wrapper">
          {filterControls}
        </div>
      )}
      {/* Bulk actions appear only after one or more products are selected. */}
      {selectedProductIds.length > 0 && (
        <Reveal className="inventory-table__bulk-actions" role="toolbar" aria-label="Bulk selection actions">
          <div className="inventory-table__bulk-summary">
            <span className="inventory-table__bulk-badge">
              <CheckSquare size={13} aria-hidden="true" />
              {selectedProductIds.length}
            </span>
            <span className="inventory-table__bulk-count-label">
              {selectedProductIds.length === 1 ? "product selected" : "products selected"}
            </span>
            <button
              type="button"
              className="inventory-table__bulk-clear-btn"
              onClick={() => setSelectedProductIds([])}
              title="Clear selection"
            >
              <X size={13} aria-hidden="true" />
              <span>Deselect</span>
            </button>
          </div>

          <div className="inventory-table__bulk-controls">
            <button
              type="button"
              className="inventory-table__bulk-action-btn"
              onClick={() => {
                if (selectedProductIds.length === 1) {
                  onAdjustStock?.(
                    products.find((product) => product.id === selectedProductIds[0]),
                  );
                }
              }}
              disabled={selectedProductIds.length !== 1}
              title={selectedProductIds.length === 1 ? "Adjust selected product stock" : "Select exactly one product to adjust stock"}
            >
              <PackagePlus size={14} aria-hidden="true" />
              <span>Adjust stock</span>
            </button>

            <div className="inventory-table__bulk-select-wrap">
              <CustomSelect
                value=""
                placeholder="Change status"
                aria-label="Change status for selected products"
                onChange={(event) => {
                  if (event.target.value) {
                    onChangeStatus?.(selectedProductIds, event.target.value);
                  }
                }}
              >
                <option value="active">Active</option>
                <option value="draft">Draft</option>
                <option value="archived">Archived</option>
              </CustomSelect>
            </div>

            <div className="inventory-table__bulk-select-wrap">
              <CustomSelect
                value=""
                placeholder="Add to category"
                aria-label="Add selected products to a category"
                onChange={(event) => {
                  if (event.target.value) {
                    onChangeCategory?.(selectedProductIds, event.target.value);
                  }
                }}
              >
                {categories.map((category) => (
                  <option key={category.id} value={category.id}>
                    {category.name}
                  </option>
                ))}
              </CustomSelect>
            </div>

            <button
              type="button"
              className="inventory-table__bulk-action-btn"
              onClick={() => onExportSelected?.(selectedProductIds)}
              title="Export selected products"
            >
              <Download size={14} aria-hidden="true" />
              <span>Export</span>
            </button>

            <button
              type="button"
              className="inventory-table__bulk-action-btn inventory-table__bulk-action-btn--danger"
              onClick={() => onChangeStatus?.(selectedProductIds, "archived")}
              title="Delete / archive selected products"
            >
              <Trash2 size={14} aria-hidden="true" />
              <span>Delete</span>
            </button>
          </div>
        </Reveal>
      )}

      {/* Scroll wrapper keeps the wide inventory table usable on small screens. */}
      <div className="orders-table__scroll">
        <table className="orders-table inventory-table">
          <thead>
            <tr>
              <th className="orders-table__checkbox-column">
                <input
                  type="checkbox"
                  checked={allProductsSelected}
                  onChange={toggleAllProducts}
                  aria-label="Select all products"
                />
              </th>
              <th className="orders-table__expand-column"></th>
              <SortableHeader columnKey="product" label="Product" sorting={sorting} />
              <SortableHeader columnKey="sku" label="SKU / Barcode" sorting={sorting} />
              <SortableHeader columnKey="category" label="Category" sorting={sorting} />
              <SortableHeader columnKey="price" label="Price" sorting={sorting} />
              <SortableHeader columnKey="weight" label="Weight" sorting={sorting} />
              <SortableHeader columnKey="stock" label="Stock" sorting={sorting} />
              <SortableHeader columnKey="status" label="Status" sorting={sorting} />
              <th className="orders-table__actions-heading">Actions</th>
            </tr>
          </thead>

          <tbody>
            {pagination.pageItems.map((product) => {
              // Values calculated separately for the current product row.
              const isExpanded = expandedProductId === product.id;
              const isSelected = selectedProductIds.includes(product.id);
              const stockStatus = getProductStockStatus(product);

              return (
                <Fragment key={product.id}>
                  <tr
                    className={
                      isSelected ? "orders-table__row--selected" : ""
                    }
                  >
                    <td>
                      <input
                        type="checkbox"
                        checked={isSelected}
                        onChange={() => toggleSelectedProduct(product.id)}
                        aria-label={`Select ${product.name}`}
                      />
                    </td>

                    <td>
                      <button
                        className="orders-table__expand-button"
                        type="button"
                        onClick={() => toggleExpandedProduct(product.id)}
                        aria-expanded={isExpanded}
                        aria-label={
                          isExpanded
                            ? `Collapse ${product.name}`
                            : `Expand ${product.name}`
                        }
                      >
                        {isExpanded ? (
                          <ChevronDown size={18} aria-hidden="true" />
                        ) : (
                          <ChevronRight size={18} aria-hidden="true" />
                        )}
                      </button>
                    </td>

                    <td>
                      <div className="inventory-table__product">
                        <ProductImage product={product} />
                        <div>
                          <strong>{product.name}</strong>
                          <span className="orders-table__secondary">
                            {product.productType}
                          </span>
                          {product.hasSizes && (
                            <span className="inventory-table__variant-count">
                              {product.sizes.length} sizes
                            </span>
                          )}
                        </div>
                      </div>
                    </td>

                    <td>
                      <strong>
                        {product.hasSizes ? "Multiple SKUs" : product.sku}
                      </strong>
                      <span className="orders-table__secondary">
                        {product.hasSizes
                          ? "View size details"
                          : product.barcode}
                      </span>
                    </td>

                    <td>{product.category || "Uncategorized"}</td>
                    <td className="orders-table__total">
                      {formatCurrency(product.sellingPrice)}
                    </td>
                    <td>{product.weightKg.toFixed(2)} kg</td>
                    <td>
                      <strong>{getProductStock(product)}</strong>
                    </td>
                    <td>
                      <span
                        className={`inventory-table__status inventory-table__status--${stockStatus}`}
                      >
                        {formatStatus(stockStatus)}
                      </span>
                    </td>
                    <td>
                      <ActionMenu label={`More actions for ${product.name}`} items={[
                        { label: "Edit product", icon: <Pencil size={16} />, onClick: () => onEditProduct?.(product) },
                        { label: "Adjust stock", icon: <PackagePlus size={16} />, onClick: () => onAdjustStock?.(product) },
                        { label: "View reviews", icon: <Star size={16} />, onClick: () => onViewReviews?.(product) },
                        { label: "Open product chat", icon: <ExternalLink size={16} />, onClick: () => onOpenProductChat?.(product), disabled: !product.shortCode },
                        { label: "Copy product chat link", icon: <Link size={16} />, onClick: () => onCopyProductChatLink?.(product), disabled: !product.shortCode },
                        { label: "Remove product", icon: <Trash2 size={16} />, danger: true, onClick: () => onRemoveProduct?.(product) },
                      ]} />
                    </td>
                  </tr>

                  {/* Show the correct expanded layout for sized or simple products. */}
                  {isExpanded && (
                    <tr className="inventory-table__details-row">
                      <td className="inventory-table__details-cell" colSpan={10}>
                        {product.hasSizes ? (
                          <SizeStockDetails
                            product={product}
                            onViewReviews={onViewReviews}
                            onAdjustStock={onAdjustStock}
                            onEditProduct={onEditProduct}
                            onRemoveProduct={onRemoveProduct}
                          />
                        ) : (
                          <SimpleProductDetails
                            product={product}
                            onViewReviews={onViewReviews}
                            onAdjustStock={onAdjustStock}
                            onEditProduct={onEditProduct}
                            onRemoveProduct={onRemoveProduct}
                          />
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>

      <TablePagination pagination={pagination} label="products" />
    </ScrollReveal>
  );
}

export default InventoryTable;
