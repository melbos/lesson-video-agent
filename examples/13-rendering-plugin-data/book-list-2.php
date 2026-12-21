    $books = get_posts( $args );

    if ( empty( $books ) ) {
        return '<p>' . esc_html__( 'No books found.', 'bookstore' ) . '</p>';
    }

    ob_start();
    ?>
    <ul class="bookstore-list">
        <?php foreach ( $books as $book ) : ?>
            <li><?php echo esc_html( $book->post_title ); ?></li>
        <?php endforeach; ?>
    </ul>
    <?php
    return ob_get_clean();
}
