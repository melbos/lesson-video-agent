add_shortcode( 'book_list', 'bookstore_render_book_list' );

function bookstore_render_book_list( $atts ) {
    $atts = shortcode_atts( [
        'author' => '',
    ], $atts, 'book_list' );

    $args = [
        'post_type'      => 'book',
        'posts_per_page' => -1,
    ];

    if ( $atts['author'] ) {
        $args['meta_query'] = [
            [
                'key'   => 'book_author',
                'value' => sanitize_text_field( $atts['author'] ),
            ],
        ];
    }
