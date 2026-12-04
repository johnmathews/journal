/**
 * Shared tile-layout types for the customizable tile grids.
 *
 * Tile widths can either be plain integer CSS grid-column spans
 * (the dashboard's original 1 = half, 2 = full model) or named
 * widths (`'third' | 'half' | 'full'`) for pages with a 3-width
 * choice on a 6-column grid. Each consumer picks one representation
 * and provides a `getSpan` function to `TileGrid` so the grid only
 * has to know "this tile takes N CSS grid columns".
 */

/**
 * Named widths used by pages that offer more than the dashboard's
 * binary half/full choice. Fitness uses all three on a 6-column
 * grid: third → span 2, half → span 3, full → span 6.
 */
export type NamedWidth = 'third' | 'half' | 'full'
