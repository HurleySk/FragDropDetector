"""
Database models and setup for FragDropDetector
"""

import json
import logging
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Union

from sqlalchemy import (
    Boolean, Column, DateTime, Float, Integer, String, Text, UniqueConstraint, create_engine, func
)
from sqlalchemy.orm import Session, declarative_base, sessionmaker

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    """Get the current UTC time without timezone info, which is how the database stores it"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(stored: Optional[datetime]) -> Optional[str]:
    """Format a stored time as ISO with its UTC offset"""
    return stored.replace(tzinfo=timezone.utc).isoformat() if stored else None


Base = declarative_base()


class Post(Base):
    """Reddit post model"""
    __tablename__ = 'posts'

    id = Column(Integer, primary_key=True)
    reddit_id = Column(String(10), unique=True, nullable=False, index=True)
    title = Column(String(300), nullable=False)
    author = Column(String(50))
    url = Column(String(500))
    selftext = Column(Text)
    link_flair_text = Column(String(100))
    score = Column(Integer, default=0)
    num_comments = Column(Integer, default=0)
    created_utc = Column(Float)
    processed = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class Drop(Base):
    """Detected drop model"""
    __tablename__ = 'drops'

    id = Column(Integer, primary_key=True)
    post_reddit_id = Column(String(10), nullable=False, index=True)
    confidence_score = Column(Float, nullable=False)
    detection_metadata = Column(Text)  # JSON string
    notified = Column(Boolean, default=False, index=True)
    notification_sent_at = Column(DateTime)
    created_at = Column(DateTime, default=utcnow)


class Setting(Base):
    """Application settings model"""
    __tablename__ = 'settings'

    id = Column(Integer, primary_key=True)
    key = Column(String(100), unique=True, nullable=False)
    value = Column(Text)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class FragranceStock(Base):
    """Fragrance stock tracking model"""
    __tablename__ = 'fragrance_stock'

    id = Column(Integer, primary_key=True)
    slug = Column(String(100), nullable=False, index=True)
    name = Column(String(300), nullable=False)
    url = Column(String(500), nullable=False)
    price = Column(String(20))
    in_stock = Column(Boolean, default=True, index=True)
    # Original fragrance info (what Montagne is cloning)
    original_brand = Column(String(100))
    original_name = Column(String(200))
    parfumo_id = Column(String(200))
    parfumo_score = Column(Float)  # 0-10 scale
    parfumo_votes = Column(Integer)
    gender = Column(String(20))  # male, female, unisex
    parfumo_not_found = Column(Boolean, default=False)  # Mark if Parfumo search failed
    last_searched = Column(DateTime)  # Last time we searched Parfumo
    original_rating = Column(Float)  # Rating from original brand site if available
    original_reviews_count = Column(Integer)
    rating_last_updated = Column(DateTime)
    first_seen = Column(DateTime, default=utcnow)
    last_seen = Column(DateTime, default=utcnow)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class StockChange(Base):
    """Stock change history model"""
    __tablename__ = 'stock_changes'

    id = Column(Integer, primary_key=True)
    fragrance_slug = Column(String(100), nullable=False, index=True)
    change_type = Column(String(50), nullable=False)  # 'new', 'restocked', 'out_of_stock', 'price_change'
    old_value = Column(String(500))  # Previous price or stock status
    new_value = Column(String(500))  # New price or stock status
    detected_at = Column(DateTime, default=utcnow)
    notified = Column(Boolean, default=False)


class SwapListing(Base):
    """A wanted fragrance found in a swap subreddit post"""
    __tablename__ = 'swap_listings'
    __table_args__ = (UniqueConstraint('post_reddit_id', 'wanted'),)

    id = Column(Integer, primary_key=True)
    post_reddit_id = Column(String(10), nullable=False, index=True)
    wanted = Column(String(200), nullable=False)
    title = Column(String(300), nullable=False)
    author = Column(String(50))
    url = Column(String(500))
    listing_text = Column(Text)
    created_utc = Column(Float)
    notified = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utcnow)


def _fragrance_dict(row: FragranceStock) -> Dict[str, Any]:
    """Convert a fragrance to a dictionary, without its slug"""
    return {
        'name': row.name,
        'url': row.url,
        'price': row.price,
        'in_stock': row.in_stock,
        'last_seen': _iso(row.last_seen),
        'original_brand': row.original_brand,
        'original_name': row.original_name,
        'parfumo_id': row.parfumo_id,
        'parfumo_score': row.parfumo_score,
        'parfumo_votes': row.parfumo_votes,
        'gender': row.gender,
        'parfumo_not_found': row.parfumo_not_found,
        'rating_last_updated': _iso(row.rating_last_updated)
    }


class Database:
    """
    Reads and writes everything the application stores

    Methods raise on database errors, so callers never mistake a failed save for a finished one.
    """

    def __init__(self, db_path: Union[str, Path]) -> None:
        """
        Open the database, creating the file and tables if needed

        Args:
            db_path: Path to the SQLite database file
        """
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            f'sqlite:///{db_path}',
            connect_args={'check_same_thread': False, 'timeout': 30}
        )
        self._sessions = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)
        Base.metadata.create_all(self.engine)
        logger.info(f"Database initialized at {db_path}")

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Open a session that commits at the end, or rolls back if anything raises"""
        with self._sessions.begin() as session:
            yield session

    def get_setting(self, key: str) -> Optional[str]:
        """Get a stored application value"""
        with self.session() as session:
            row = session.query(Setting).filter_by(key=key).first()
            return row.value if row else None

    def set_setting(self, key: str, value: Optional[str]) -> None:
        """Store an application value"""
        with self.session() as session:
            row = session.query(Setting).filter_by(key=key).first()
            if row is None:
                row = Setting(key=key)
                session.add(row)
            row.value = value

    def get_last_check_time(self) -> float:
        """Get the timestamp of the last drop check, 0 if there was none"""
        return float(self.get_setting('last_check_time') or 0)

    def set_last_check_time(self, timestamp: float) -> None:
        """Set the timestamp of the last drop check"""
        self.set_setting('last_check_time', str(timestamp))

    def save_posts(self, posts: Iterable[Dict[str, Any]]) -> None:
        """Save Reddit posts, updating the score and comment count of known ones"""
        with self.session() as session:
            for post in {post['id']: post for post in posts}.values():
                row = session.query(Post).filter_by(reddit_id=post['id']).first()
                if row is None:
                    row = Post(
                        reddit_id=post['id'],
                        title=post['title'],
                        author=post.get('author'),
                        url=post.get('url'),
                        selftext=post.get('selftext'),
                        link_flair_text=post.get('link_flair_text'),
                        created_utc=post.get('created_utc')
                    )
                    session.add(row)
                row.score = post.get('score', 0)
                row.num_comments = post.get('num_comments', 0)

    def save_drop(self, drop: Dict[str, Any]) -> Optional[int]:
        """
        Save a detected drop, or find the one already saved for its post

        Args:
            drop: Post dictionary with detection results

        Returns:
            Drop ID, or None if this drop was already alerted
        """
        with self.session() as session:
            row = session.query(Drop).filter_by(post_reddit_id=drop['id']).first()
            if row is None:
                row = Drop(
                    post_reddit_id=drop['id'],
                    confidence_score=drop['confidence'],
                    detection_metadata=json.dumps(drop.get('detection_metadata', {}))
                )
                session.add(row)
                session.flush()
            return None if row.notified else row.id

    def mark_drop_notified(self, drop_id: int) -> None:
        """Mark a drop as notified"""
        with self.session() as session:
            session.query(Drop).filter_by(id=drop_id).update(
                {'notified': True, 'notification_sent_at': utcnow()})

    def delete_drop(self, drop_id: int) -> bool:
        """Delete a drop; returns False if there is no such drop"""
        with self.session() as session:
            return session.query(Drop).filter_by(id=drop_id).delete() > 0

    def get_drop_count(self) -> int:
        """Get total number of drops detected"""
        return self._count(Drop)

    def get_post_count(self) -> int:
        """Get total number of posts processed"""
        return self._count(Post)

    def get_fragrance_count(self) -> int:
        """Get total number of fragrances tracked"""
        return self._count(FragranceStock)

    def _count(self, model: Any) -> int:
        with self.session() as session:
            return session.query(func.count(model.id)).scalar()

    def get_recent_drops(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent drops with post information"""
        with self.session() as session:
            rows = session.query(Drop, Post).join(
                Post, Drop.post_reddit_id == Post.reddit_id
            ).order_by(Drop.created_at.desc()).limit(limit)
            return [{
                'id': drop.id,
                'title': post.title,
                'author': post.author,
                'url': post.url,
                'confidence': drop.confidence_score,
                'created_at': _iso(drop.created_at),
                'notified': drop.notified,
                'metadata': json.loads(drop.detection_metadata) if drop.detection_metadata else {}
            } for drop, post in rows]

    def get_notified_swap_items(self, post_reddit_id: str) -> set:
        """Get the wanted fragrances already alerted for a swap post"""
        with self.session() as session:
            rows = session.query(SwapListing.wanted).filter_by(post_reddit_id=post_reddit_id, notified=True)
            return {wanted for (wanted,) in rows}

    def save_swap_listing(self, post: Dict[str, Any], wanted: str, listing_text: str, notified: bool) -> None:
        """Save a wanted fragrance found in a swap post, or update it if it's already saved"""
        with self.session() as session:
            row = session.query(SwapListing).filter_by(post_reddit_id=post['id'], wanted=wanted).first()
            if row is None:
                row = SwapListing(post_reddit_id=post['id'], wanted=wanted)
                session.add(row)
            row.title = post['title']
            row.author = post.get('author')
            row.url = post.get('url')
            row.listing_text = listing_text
            row.created_utc = post.get('created_utc')
            row.notified = notified

    def get_recent_swap_listings(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Get recently found swap listings, newest first"""
        with self.session() as session:
            rows = session.query(SwapListing).order_by(SwapListing.created_utc.desc()).limit(limit)
            return [{
                'id': row.id,
                'wanted': row.wanted,
                'title': row.title,
                'author': row.author,
                'url': row.url,
                'listing_text': row.listing_text,
                'notified': row.notified,
                'created_at': _iso(row.created_at)
            } for row in rows]

    def save_stock_scan(self, products: Iterable[Dict[str, Any]], changes: Iterable[Dict[str, Any]] = ()) -> None:
        """
        Save a stock scan together with the changes it revealed

        Both go into one transaction: if it fails, the next scan finds the same changes again.

        Args:
            products: Dictionaries with slug, name, url, price and in_stock
            changes: Dictionaries with fragrance_slug, change_type, old_value and new_value
        """
        now = utcnow()
        with self.session() as session:
            known = {row.slug: row for row in session.query(FragranceStock)}
            for product in products:
                row = known.get(product['slug'])
                if row is None:
                    row = known[product['slug']] = FragranceStock(slug=product['slug'])
                    session.add(row)
                row.name = product['name']
                row.url = product['url']
                row.price = product['price']
                row.in_stock = product['in_stock']
                row.last_seen = now
            session.add_all(StockChange(**change) for change in changes)

    def get_recent_stock_changes(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent stock changes"""
        with self.session() as session:
            rows = session.query(StockChange, FragranceStock).join(
                FragranceStock, StockChange.fragrance_slug == FragranceStock.slug
            ).order_by(StockChange.detected_at.desc()).limit(limit)
            return [{
                'id': change.id,
                'fragrance_name': fragrance.name,
                'fragrance_slug': fragrance.slug,
                'change_type': change.change_type,
                'old_value': change.old_value,
                'new_value': change.new_value,
                'detected_at': _iso(change.detected_at),
                'notified': change.notified,
                'product_url': fragrance.url
            } for change, fragrance in rows]

    def delete_stock_change(self, change_id: int) -> bool:
        """Delete a stock change; returns False if there is no such change"""
        with self.session() as session:
            return session.query(StockChange).filter_by(id=change_id).delete() > 0

    def get_all_fragrances(self) -> Dict[str, Dict[str, Any]]:
        """Get all fragrances as dict keyed by slug"""
        with self.session() as session:
            return {row.slug: _fragrance_dict(row) for row in session.query(FragranceStock)}

    def get_fragrance(self, slug: str) -> Optional[Dict[str, Any]]:
        """Get one fragrance, or None if it isn't tracked"""
        with self.session() as session:
            row = session.query(FragranceStock).filter_by(slug=slug).first()
            return _fragrance_dict(row) if row else None

    def update_fragrance(self, slug: str, **values: Any) -> bool:
        """
        Update columns of a tracked fragrance

        Args:
            slug: Fragrance slug
            values: Column names and their new values

        Returns:
            False if the fragrance isn't tracked
        """
        with self.session() as session:
            row = session.query(FragranceStock).filter_by(slug=slug).first()
            if row is None:
                logger.warning(f"Fragrance {slug} isn't tracked, nothing updated")
                return False
            for column, value in values.items():
                setattr(row, column, value)
            return True

    def save_parfumo_rating(self, slug: str, parfumo_url: str, rating: Dict[str, Any]) -> bool:
        """
        Save a Parfumo link and rating; returns False if the fragrance isn't tracked

        Args:
            slug: Fragrance slug
            parfumo_url: Parfumo page of the original fragrance
            rating: Dictionary with score, votes and gender; missing values keep the stored ones
        """
        values = {
            'parfumo_score': rating.get('score'),
            'parfumo_votes': rating.get('votes'),
            'gender': rating.get('gender')
        }
        now = utcnow()
        return self.update_fragrance(
            slug,
            parfumo_id=parfumo_url,
            parfumo_not_found=False,
            rating_last_updated=now,
            last_searched=now,
            **{column: value for column, value in values.items() if value is not None}
        )

    def mark_parfumo_not_found(self, slug: str) -> bool:
        """Mark a fragrance as not found on Parfumo; returns False if it isn't tracked"""
        return self.update_fragrance(slug, parfumo_not_found=True, last_searched=utcnow())

    def get_fragrances_needing_parfumo_update(
        self,
        force: bool = False,
        skip_not_found_days: int = 90,
        max_rating_age_days: int = 7
    ) -> List[str]:
        """
        Get the fragrances whose Parfumo data is missing or stale

        Args:
            force: Also include fragrances with a recent rating
            skip_not_found_days: Leave out fragrances that weren't found within this many days
            max_rating_age_days: A rating older than this is stale

        Returns:
            Slugs, those without a rating first, then the oldest ratings
        """
        not_found_cutoff = utcnow() - timedelta(days=skip_not_found_days)
        stale_cutoff = utcnow() - timedelta(days=max_rating_age_days)

        with self.session() as session:
            rows = session.query(FragranceStock).all()

        due = [
            row for row in rows
            if not (row.parfumo_not_found and row.last_searched and row.last_searched > not_found_cutoff)
            and (force or not row.rating_last_updated or row.rating_last_updated <= stale_cutoff)
        ]
        due.sort(key=lambda row: (row.parfumo_score is not None, row.rating_last_updated or datetime.min))
        return [row.slug for row in due]

    def get_unmatched_fragrances(self) -> List[Dict[str, Any]]:
        """Get fragrances whose original is known but has no Parfumo link"""
        with self.session() as session:
            rows = session.query(FragranceStock).filter(
                FragranceStock.parfumo_id.is_(None),
                FragranceStock.original_brand.isnot(None)
            ).order_by(FragranceStock.name)
            return [{
                'slug': row.slug,
                'name': row.name,
                'original_brand': row.original_brand,
                'original_name': row.original_name,
                'in_stock': row.in_stock
            } for row in rows]

    def get_parfumo_summary(self) -> Dict[str, Any]:
        """Count the fragrances with Parfumo data and get the time the last rating was fetched"""
        with self.session() as session:
            linked, rated, not_found, last_update = session.query(
                func.count(FragranceStock.parfumo_id),
                func.count(FragranceStock.parfumo_score),
                func.count(FragranceStock.id).filter(FragranceStock.parfumo_not_found.is_(True)),
                func.max(FragranceStock.rating_last_updated)
            ).one()
        return {
            'total_mapped': linked,
            'total_with_ratings': rated,
            'total_not_found': not_found,
            'last_full_update': _iso(last_update)
        }
