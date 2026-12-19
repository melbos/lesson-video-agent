<?php
/**
 * The template for displaying a single book.
 *
 * @package Bookstore
 */

get_header();
?>

<main id="primary" class="site-main">
    <?php while ( have_posts() ) : the_post(); ?>
        <article <?php post_class(); ?>>
            <h1><?php the_title(); ?></h1>

            <?php the_content(); ?>
        </article>
    <?php endwhile; ?>
</main>

<?php
get_sidebar();
get_footer();
