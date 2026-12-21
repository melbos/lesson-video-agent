add_filter( 'the_content', 'bookstore_append_price_to_content' );
function bookstore_append_price_to_content( $content ) {
    if ( ! is_singular( 'book' ) || ! in_the_loop() || ! is_main_query() ) {
        return $content;
    }

    $price = bookstore_get_the_price();

    if ( ! $price ) {
        return $content;
    }

    return $content . '<p class="bookstore-price">' . esc_html( $price ) . '</p>';
}
