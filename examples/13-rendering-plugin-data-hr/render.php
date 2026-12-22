<?php
/**
 * Server-side rendering for the bookstore/book-price block.
 *
 * @var array    $attributes Block attributes.
 * @var string   $content    Block default content.
 * @var WP_Block $block      Block instance.
 */

$post_id = $block->context['postId'] ?? get_the_ID();
$price   = get_post_meta( $post_id, 'book_price', true );

if ( ! $price ) {
    return '';
}
?>
<p <?php echo get_block_wrapper_attributes(); ?>>
    <?php echo esc_html( '$' . number_format_i18n( (float) $price, 2 ) ); ?>
</p>
