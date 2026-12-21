function bookstore_the_price() {
    echo esc_html( bookstore_get_the_price() );
}

function bookstore_get_the_price() {
    $price = get_post_meta( get_the_ID(), 'book_price', true );

    return $price ? '$' . number_format_i18n( (float) $price, 2 ) : '';
}
